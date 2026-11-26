from dataclasses import dataclass

# sha256：计算随机会话凭证的摘要，用于生成 Redis 键。
from hashlib import sha256

# json：将会话数据转换为字符串保存，再从字符串还原。
import json

# token_urlsafe：生成安全随机凭证。
from secrets import token_urlsafe

from uuid import UUID

from redis import Redis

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
def create_session(client: Redis, user_id: UUID, session_version: int, *, ttl_seconds: int = 28800) -> str:
    # 默认有效期为 28800 秒，也就是 8 小时。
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