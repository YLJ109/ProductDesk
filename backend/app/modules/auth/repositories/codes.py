"""验证码摘要与发送冷却。"""

from hashlib import sha256
from typing import Literal
from uuid import uuid4

from redis import Redis

from app.core.config import get_settings

CodePurpose = Literal["login", "reset_password"]


def cooldown_key(email_normalized: str) -> str:
    digest = sha256(email_normalized.encode("utf-8")).hexdigest()

    return f"productdesk:login:cooldown:{digest}"


def acquire_send_slot(client: Redis, email_normalized: str, *, cooldown_seconds: int | None = None) -> str | None:
    if cooldown_seconds is None:
        cooldown_seconds = get_settings().auth_code_cooldown_seconds
    if cooldown_seconds < 1:
        raise ValueError("冷却时间必须大于等于 1 秒")

    key = cooldown_key(email_normalized)
    token = uuid4().hex

    acquired = client.set(key, token, nx=True, ex=cooldown_seconds)

    return token if acquired else None


def challenge_key(email_normalized: str, *, purpose: CodePurpose = "login") -> str:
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
    client: Redis, email_normalized: str, digest: str, *, ttl_seconds: int | None = None, purpose: CodePurpose = "login"
) -> None:
    if ttl_seconds is None:
        ttl_seconds = get_settings().auth_code_ttl_seconds
    if ttl_seconds < 1:
        raise ValueError("验证码有效期必须大于等于 1 秒")

    code_key = challenge_key(email_normalized, purpose=purpose)
    error_key = attempts_key(email_normalized, purpose=purpose)

    with client.pipeline(transaction=True) as pipe:
        pipe.set(code_key, digest, ex=ttl_seconds)
        pipe.delete(error_key)
        pipe.execute()


# KEYS：摘要键、错误计数键；ARGV：候选摘要、最大错误次数。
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
    max_attempts: int | None = None,
    purpose: CodePurpose = "login",
) -> Literal["ok", "missing", "invalid", "exhausted"]:
    if max_attempts is None:
        max_attempts = get_settings().auth_code_max_attempts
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


# 只清除本轮摘要，避免误删并发生成的新验证码。
DISCARD_CODE_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1], KEYS[2])
end
return 0
"""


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
