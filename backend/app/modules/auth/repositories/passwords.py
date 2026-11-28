"""首次设置密码凭证与失败计数。"""

from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

from redis import Redis

from app.core.config import get_settings


def setup_ticket_key(ticket: str) -> str:
    digest = sha256(ticket.encode("utf-8")).hexdigest()
    return f"productdesk:auth:password-setup:{digest}"


def create_setup_ticket(client: Redis, user_id: UUID, *, ttl_seconds: int | None = None) -> str:
    if ttl_seconds is None:
        ttl_seconds = get_settings().password_setup_ttl_seconds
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


def password_failures_key(email_normalized: str) -> str:
    digest = sha256(email_normalized.encode("utf-8")).hexdigest()
    return f"productdesk:auth:password-failures:{digest}"


# 原子增加计数；重复失败不延长有效期。
PASSWORD_FAILURE_SCRIPT = """
local attempts = redis.call('INCR', KEYS[1])

-- 只在第一次失败时开始计时，后续失败不延长这个时间窗口。
if attempts == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end

return attempts
"""


def record_password_failure(client: Redis, email_normalized: str, *, ttl_seconds: int) -> int:
    if ttl_seconds is None:
        ttl_seconds = get_settings().password_setup_ttl_seconds
    if ttl_seconds < 1:
        raise ValueError("密码失败计数有效期必须大于等于 1 秒")

    attempts = client.eval(
        PASSWORD_FAILURE_SCRIPT,
        1,
        password_failures_key(email_normalized),
        ttl_seconds,
    )

    return int(attempts)


def get_password_failures(client: Redis, email_normalized: str) -> int:
    raw = client.get(password_failures_key(email_normalized))
    return 0 if raw is None else int(raw)


def clear_password_failures(client: Redis, email_normalized: str) -> None:
    client.delete(password_failures_key(email_normalized))
