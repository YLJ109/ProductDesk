"""正式会话与预登录凭证。"""

import json
from dataclasses import dataclass
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

from redis import Redis


@dataclass(frozen=True)
class SessionData:
    user_id: UUID
    session_version: int
    csrf_token: str


def session_key(token: str) -> str:
    digest = sha256(token.encode("utf-8")).hexdigest()
    return f"productdesk:auth:session:{digest}"


def create_session(client: Redis, user_id: UUID, session_version: int, *, ttl_seconds: int) -> str:
    if ttl_seconds < 1:
        raise ValueError("登录会话有效期必须大于等于 1 秒")

    if session_version < 1:
        raise ValueError("登录会话版本必须大于等于 1")

    token = token_urlsafe(32)

    csrf_token = token_urlsafe(32)

    payload = {
        "user_id": str(user_id),
        "session_version": session_version,
        "csrf_token": csrf_token,
    }

    created = client.set(
        session_key(token),
        json.dumps(payload),
        nx=True,
        ex=ttl_seconds,
    )

    if not created:
        raise RuntimeError("登录会话凭证生成冲突，请重新登录")

    return token


def get_session(client: Redis, token: str) -> SessionData | None:
    if len(token) != 43:
        return None

    raw = client.get(session_key(token))

    if raw is None:
        return None

    try:
        payload = json.loads(raw)

        if not isinstance(payload, dict):
            return None

        user_id = UUID(payload["user_id"])
        version = payload["session_version"]
        csrf_token = payload["csrf_token"]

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
        return None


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


def get_prelogin_csrf(client: Redis, token: str) -> str | None:
    if len(token) != 43 or not token.isascii():
        return None

    csrf_token = client.get(prelogin_key(token))

    if not isinstance(csrf_token, str):
        return None

    if len(csrf_token) != 43 or not csrf_token.isascii():
        return None

    return csrf_token


def delete_prelogin(client: Redis, token: str) -> None:
    if len(token) != 43 or not token.isascii():
        return

    client.delete(prelogin_key(token))
