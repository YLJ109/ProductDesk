"""认证相关的 Redis 数据操作，统一放在本文件。

按顺序分为：发送冷却和验证码、首次设置密码凭证、正式登录会话。
本层只读写 Redis，不发送邮件，不决定账号能否登录，不提交数据库事务。
Redis 键前缀、有效期和 Lua 脚本保持不变，已有验证码及会话可以继续使用。
"""

import json
from dataclasses import dataclass
from hashlib import sha256
from secrets import token_urlsafe
from typing import Literal
from uuid import UUID, uuid4

from redis import Redis

# 一、验证码发送冷却、摘要存取和一次性验证


def cooldown_key(email_normalized: str) -> str:

    digest = sha256(email_normalized.encode("utf-8")).hexdigest()

    return f"productdesk:login:cooldown:{digest}"


def acquire_send_slot(client: Redis, email_normalized: str, *, cooldown_seconds: int = 60) -> str | None:
    if cooldown_seconds < 1:
        raise ValueError("冷却时间必须大于等于 1 秒")

    key = cooldown_key(email_normalized)
    token = uuid4().hex

    acquired = client.set(key, token, nx=True, ex=cooldown_seconds)

    return token if acquired else None


CodePurpose = Literal["login", "reset_password"]


def challenge_key(email_normalized: str, *, purpose: CodePurpose = "login") -> str:
    # 类型注解不会自动检查运行时传入的字符串，因此显式检查。
    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

    digest = sha256(email_normalized.encode("utf-8")).hexdigest()
    return f"productdesk:auth:{purpose}:code:{digest}"


def attempts_key(email_normalized: str, *, purpose: CodePurpose = "login") -> str:
    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

    digest = sha256(email_normalized.encode("utf-8")).hexdigest()
    return f"productdesk:auth:{purpose}:attempts:{digest}"


def save_code_digest(
    client: Redis, email_normalized: str, digest: str, *, ttl_seconds: int = 300, purpose: CodePurpose = "login"
) -> None:
    if ttl_seconds < 1:
        raise ValueError("验证码有效期必须大于等于 1 秒")

    # 先生成两个键，同时检查用途是否合法。
    code_key = challenge_key(email_normalized, purpose=purpose)
    error_key = attempts_key(email_normalized, purpose=purpose)

    with client.pipeline(transaction=True) as pipe:
        pipe.set(code_key, digest, ex=ttl_seconds)
        pipe.delete(error_key)
        pipe.execute()


# 交给 Redis 执行的 Lua 脚本。
# Python 只将三引号中的内容保存为字符串，由下面的 eval 发送给 Redis。
#
# KEYS[1]：验证码摘要键。
# KEYS[2]：错误次数键。
# ARGV[1]：本次输入对应的摘要。
# ARGV[2]：允许的最大错误次数。

# 三引号内部是 Lua 语言，所以注释使用 --，不是 Python 的 #。
VERIFY_CODE_SCRIPT = """
-- 读取本轮验证码摘要。
local stored = redis.call('GET', KEYS[1])

-- 找不到摘要：尚未申请、已过期，或者已经被使用。
if not stored then
    return 'missing'
end

-- 摘要一致：验证成功，同时删除摘要和错误次数。
-- 删除后，同一个验证码无法再次验证成功。
if stored == ARGV[1] then
    redis.call('DEL', KEYS[1], KEYS[2])
    return 'ok'
end

-- 摘要不同：错误次数加一；键不存在时从 1 开始。
local attempts = redis.call('INCR', KEYS[2])

-- PTTL 查询验证码剩余有效时间，单位为毫秒。
local remaining = redis.call('PTTL', KEYS[1])

-- 已经失效时清理数据，不再继续验证。
if remaining <= 0 then
    redis.call('DEL', KEYS[1], KEYS[2])
    return 'missing'
end

-- 错误次数与验证码同时过期，避免留下无效计数。
redis.call('PEXPIRE', KEYS[2], remaining)

-- tonumber 将参数转换为数字，再判断是否达到错误上限。
-- 达到上限后销毁本轮验证码，必须重新申请。
if attempts >= tonumber(ARGV[2]) then
    redis.call('DEL', KEYS[1], KEYS[2])
    return 'exhausted'
end

-- 输入错误，但尚未达到上限。
return 'invalid'
"""


def verify_code_digest(
    client: Redis,
    email_normalized: str,
    candidate_digest: str,
    *,
    max_attempts: int = 5,
    purpose: CodePurpose = "login",
) -> Literal["ok", "missing", "invalid", "exhausted"]:
    if max_attempts < 1:
        raise ValueError("最大尝试次数必须大于等于 1")

    result = client.eval(
        VERIFY_CODE_SCRIPT,
        2,
        challenge_key(email_normalized, purpose=purpose),
        attempts_key(email_normalized, purpose=purpose),
        candidate_digest,
        max_attempts,
    )
    return result


# 【新增】邮件发送失败时，只删除本次发送对应的验证码。
# 先比较摘要，避免较早请求的失败清理误删后来生成的新验证码。
DISCARD_CODE_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1], KEYS[2])
end
return 0
"""


# 【新增】清理指定摘要对应的验证码，返回是否执行了删除。
def discard_code_digest(
    client: Redis, email_normalized: str, expected_digest: str, *, purpose: CodePurpose = "login"
) -> bool:
    deleted = client.eval(
        DISCARD_CODE_SCRIPT,
        2,
        challenge_key(email_normalized, purpose=purpose),
        attempts_key(email_normalized, purpose=purpose),
        expected_digest,
    )
    return deleted > 0


# 二、首次设置密码的短期一次性凭证


def setup_ticket_key(ticket: str) -> str:
    digest = sha256(ticket.encode("utf-8")).hexdigest()
    return f"productdesk:auth:password-setup:{digest}"


def create_setup_ticket(client: Redis, user_id: UUID, *, ttl_seconds: int = 300) -> str:
    if ttl_seconds < 1:
        raise ValueError("设置密码凭证有效期必须大于等于1秒")

    ticket = token_urlsafe(32)

    created = client.set(setup_ticket_key(ticket), str(user_id), nx=True, ex=ttl_seconds)

    if not created:
        raise RuntimeError("设置密码凭证生成冲突,请重新申请")

    return ticket


def consume_setup_ticket(client: Redis, ticket: str) -> UUID | None:
    if len(ticket) != 43:
        return None

    user_id = client.getdel(setup_ticket_key(ticket))

    if user_id is None:
        return None

    return UUID(user_id)


# 三、正式登录会话：可重复读取，退出时删除

# sha256：计算随机会话凭证的摘要，用于生成 Redis 键。

# json：将会话数据转换为字符串保存，再从字符串还原。

# token_urlsafe：生成安全随机凭证。


# 服务端保存的登录会话数据。
@dataclass(frozen=True)
class SessionData:
    user_id: UUID
    session_version: int
    csrf_token: str


# 根据浏览器携带的原始凭证生成 Redis 键。
def session_key(token: str) -> str:
    digest = sha256(token.encode("utf-8")).hexdigest()
    return f"productdesk:auth:session:{digest}"


# 创建正式登录会话，返回原始凭证。
def create_session(client: Redis, user_id: UUID, session_version: int, *, ttl_seconds: int) -> str:
    # 有效期由业务层传入，实际时长统一在 .env 中配置。
    if ttl_seconds < 1:
        raise ValueError("登录会话有效期必须大于等于 1 秒")

    if session_version < 1:
        raise ValueError("登录会话版本必须大于等于 1")

    # token：后续通过 HttpOnly Cookie 交给浏览器。
    token = token_urlsafe(32)

    # csrf_token：后续用于校验修改数据的请求，防止跨站请求伪造。
    # 它与登录凭证分开生成，两者用途不同。
    csrf_token = token_urlsafe(32)

    payload = {
        "user_id": str(user_id),
        "session_version": session_version,
        "csrf_token": csrf_token,
    }

    # JSON 将字典转换为字符串，Redis 中不保存密码或密码哈希。
    created = client.set(
        session_key(token),
        json.dumps(payload),
        nx=True,
        ex=ttl_seconds,
    )

    if not created:
        raise RuntimeError("登录会话凭证生成冲突，请重新登录")

    return token


# 读取会话；不会延长有效期，也不会消耗凭证。
def get_session(client: Redis, token: str) -> SessionData | None:
    # 本模块生成的 token 固定为 43 个字符。
    if len(token) != 43:
        return None

    raw = client.get(session_key(token))

    # 不存在、已过期或已退出登录，都视为没有有效会话。
    if raw is None:
        return None

    try:
        payload = json.loads(raw)

        if not isinstance(payload, dict):
            return None

        user_id = UUID(payload["user_id"])
        version = payload["session_version"]
        csrf_token = payload["csrf_token"]

        # 不接受字符串版本号、布尔值或非正整数。
        if type(version) is not int or version < 1:
            return None

        if not isinstance(csrf_token, str) or len(csrf_token) != 43:
            return None

        return SessionData(
            user_id=user_id,
            session_version=version,
            csrf_token=csrf_token,
        )

    except (ValueError, TypeError, KeyError, AttributeError):
        # 数据格式损坏时拒绝识别身份，不放行。
        # Redis 连接错误不在这里捕获，由接口层按服务故障处理。
        return None


# 退出登录时删除当前会话。
def delete_session(client: Redis, token: str) -> None:
    if len(token) != 43:
        return

    client.delete(session_key(token))


def prelogin_key(token: str) -> str:
    digest = sha256(token.encode("utf-8")).hexdigest()
    return f"productdesk:auth:prelogin:{digest}"


def create_prelogin(client: Redis, *, ttl_seconds: int) -> tuple[str, str]:
    if ttl_seconds < 1:
        raise ValueError("预登录凭证有效期必须大于等于 1 秒")

    token = token_urlsafe(32)
    csrf_token = token_urlsafe(32)

    created = client.set(prelogin_key(token), csrf_token, nx=True, ex=ttl_seconds)

    if not created:
        raise RuntimeError("预登录凭证生成冲突，请稍后重试")

    return token, csrf_token


# 函数名与测试脚本、后续调用保持一致。
def get_prelogin_csrf(client: Redis, token: str) -> str | None:
    # 检查浏览器传入的预登录凭证。
    if len(token) != 43 or not token.isascii():
        return None

    csrf_token = client.get(prelogin_key(token))

    # Redis 中没有记录、已过期，或数据类型不正确。
    if not isinstance(csrf_token, str):
        return None

    # 检查保存的防伪令牌格式。
    if len(csrf_token) != 43 or not csrf_token.isascii():
        return None

    return csrf_token


def delete_prelogin(client: Redis, token: str) -> None:
    if len(token) != 43 or not token.isascii():
        return

    client.delete(prelogin_key(token))


def password_failures_key(email_normalized: str) -> str:
    # email_normalized：已经转小写、去除首尾空格的邮箱。
    # 使用摘要生成键，避免在 Redis 键名中直接暴露邮箱。
    digest = sha256(email_normalized.encode("utf-8")).hexdigest()
    return f"productdesk:auth:password-failures:{digest}"


# Lua：把增加次数和设置有效期放进一次原子操作。
# KEYS[1]：失败计数的 Redis 键。
# ARGV[1]：计数有效期，单位秒。
PASSWORD_FAILURE_SCRIPT = """
local attempts = redis.call('INCR', KEYS[1])

-- 只在第一次失败时开始计时，后续失败不延长这个时间窗口。
if attempts == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end

return attempts
"""


def record_password_failure(client: Redis, email_normalized: str, *, ttl_seconds: int) -> int:
    # 有效期由业务层传入，后续统一从配置读取。
    if ttl_seconds < 1:
        raise ValueError("密码失败计数有效期必须大于等于 1 秒")

    attempts = client.eval(
        PASSWORD_FAILURE_SCRIPT,
        1,
        password_failures_key(email_normalized),
        ttl_seconds,
    )

    # 返回增加后的次数，例如第一次失败返回 1。
    return int(attempts)


def get_password_failures(client: Redis, email_normalized: str) -> int:
    # 不存在或已过期时，表示当前没有失败记录。
    raw = client.get(password_failures_key(email_normalized))
    return 0 if raw is None else int(raw)


def clear_password_failures(client: Redis, email_normalized: str) -> None:
    # 密码登录成功后，清除该邮箱的失败计数。
    client.delete(password_failures_key(email_normalized))


# 六、滑块挑战与一次性密码登录票据，绑定邮箱和预登录 Cookie。
def human_binding(email: str, prelogin_token: str) -> str:
    return sha256(f"{email}\n{prelogin_token}".encode("utf-8")).hexdigest()


def human_challenge_key(binding: str) -> str:
    return f"productdesk:auth:human:challenge:{binding}"


def human_ticket_key(token: str) -> str:
    return f"productdesk:auth:human:ticket:{sha256(token.encode('utf-8')).hexdigest()}"


def human_rate_key(scope: str, value: str) -> str:
    return f"productdesk:auth:human:rate:{scope}:{sha256(value.encode('utf-8')).hexdigest()}"


HUMAN_RATE_SCRIPT = """
local allowed = 1
for _, key in ipairs(KEYS) do
    local count = redis.call('INCR', key)
    if count == 1 then redis.call('EXPIRE', key, 60) end
    if count > tonumber(ARGV[1]) then allowed = 0 end
end
return allowed
"""


def acquire_human_challenge_slot(client: Redis, email: str, prelogin_token: str, *, limit: int) -> bool:
    return bool(
        client.eval(
            HUMAN_RATE_SCRIPT, 2, human_rate_key("email", email), human_rate_key("browser", prelogin_token), limit
        )
    )


def save_human_challenge(client: Redis, binding: str, challenge_id: str, target: int, *, ttl_seconds: int) -> None:
    seconds, microseconds = client.time()
    payload = {"id": challenge_id, "target": target, "created_ms": seconds * 1000 + microseconds // 1000, "attempts": 0}
    # 同一邮箱和浏览器仅保留最新挑战，刷新后旧拼图失效。
    client.set(human_challenge_key(binding), json.dumps(payload), ex=ttl_seconds)


VERIFY_HUMAN_SCRIPT = """
local raw = redis.call('GET', KEYS[1])
if not raw then return 'expired' end
local stored = cjson.decode(raw)
if stored.id ~= ARGV[1] then return 'expired' end
local now = redis.call('TIME')
local elapsed = tonumber(now[1]) * 1000 + math.floor(tonumber(now[2]) / 1000) - stored.created_ms
local duration = tonumber(ARGV[4])
stored.attempts = stored.attempts + 1
local valid = math.abs(stored.target - tonumber(ARGV[2])) <= tonumber(ARGV[3])
    and duration >= tonumber(ARGV[5]) and duration <= elapsed + 1000
    and elapsed >= tonumber(ARGV[5])
if valid then
    local issued = redis.call('SET', KEYS[2], ARGV[7], 'EX', ARGV[8], 'NX')
    if not issued then return 'invalid' end
    redis.call('DEL', KEYS[1])
    return 'ok'
end
if stored.attempts >= tonumber(ARGV[6]) then
    redis.call('DEL', KEYS[1])
    return 'exhausted'
end
redis.call('SET', KEYS[1], cjson.encode(stored), 'KEEPTTL')
return 'invalid'
"""


def verify_human_challenge(
    client: Redis,
    binding: str,
    challenge_id: str,
    distance: float,
    duration_ms: int,
    ticket: str,
    *,
    tolerance: int,
    min_duration_ms: int,
    max_attempts: int,
    ticket_ttl_seconds: int,
) -> str:
    # 比较答案、累计错误、消耗挑战、签发票据在同一 Lua 操作中执行。
    return client.eval(
        VERIFY_HUMAN_SCRIPT,
        2,
        human_challenge_key(binding),
        human_ticket_key(ticket),
        challenge_id,
        distance,
        tolerance,
        duration_ms,
        min_duration_ms,
        max_attempts,
        binding,
        ticket_ttl_seconds,
    )


CONSUME_HUMAN_TICKET_SCRIPT = """
local stored = redis.call('GET', KEYS[1])
if not stored or stored ~= ARGV[1] then return 0 end
redis.call('DEL', KEYS[1])
return 1
"""


def consume_human_ticket(client: Redis, token: str, binding: str) -> bool:
    if len(token) != 43 or not token.isascii():
        return False
    # 错误邮箱/浏览器不能消费票据；同一票据并发只能成功一次。
    return bool(client.eval(CONSUME_HUMAN_TICKET_SCRIPT, 1, human_ticket_key(token), binding))
