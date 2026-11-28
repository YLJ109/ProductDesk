"""登录会话签发、查询与撤销。"""

from uuid import UUID

from redis import Redis
from sqlalchemy.orm import Session

from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.auth.exceptions import LoginRequiredError
from app.core.config import get_settings
from app.modules.auth.repositories import user as user_repository
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.auth.schemas.auth import (
    CurrentUserResponse,
)


def issue_login_session(session: Session, client: Redis, user_id: UUID, *, old_token: str = "") -> str:
    """读取账号当前会话版本，返回应交给浏览器 Cookie 的随机凭证。"""
    with session.begin():
        user = user_repository.get_user_by_id(session, user_id)

        if user is None or user.status != "active" or user.password_hash is None:
            raise AccountUnavailableError("账号当前无法登录")

        session_version = user.session_version

    token = sessions_repository.create_session(
        client,
        user_id,
        session_version,
        ttl_seconds=get_settings().session_ttl_seconds,
    )
    if old_token:
        sessions_repository.delete_session(client, old_token)
    return token


def get_current_user(session: Session, client: Redis, token: str) -> CurrentUserResponse:
    """检查凭证、账号和版本；只返回 ID、邮箱，不返回密码哈希。"""
    stored = sessions_repository.get_session(client, token)

    if stored is None:
        raise LoginRequiredError("请先登录,或重新登录")

    with session.begin():
        user = user_repository.get_user_by_id(session, stored.user_id)

        if user is None or user.status != "active" or user.password_hash is None:
            raise LoginRequiredError("登录状态已失效,或重新登录")

        if user.session_version != stored.session_version:
            raise LoginRequiredError("登录状态已失效,或重新登录")

        return CurrentUserResponse.model_validate(user)


def get_csrf_token(session: Session, client: Redis, token: str) -> str:
    get_current_user(session, client, token)
    return get_session_csrf(client, token)


def revoke_session(client: Redis, token: str) -> None:
    sessions_repository.delete_session(client, token)


def ensure_prelogin(client: Redis, token: str) -> tuple[str, str, bool]:
    csrf_token = sessions_repository.get_prelogin_csrf(client, token)
    if csrf_token is not None:
        return token, csrf_token, False
    token, csrf_token = sessions_repository.create_prelogin(client, ttl_seconds=get_settings().prelogin_ttl_seconds)
    return token, csrf_token, True


def get_prelogin_token(client: Redis, token: str) -> str | None:
    return sessions_repository.get_prelogin_csrf(client, token)


def get_session_csrf(client: Redis, token: str) -> str:
    stored = sessions_repository.get_session(client, token)
    if stored is None:
        raise LoginRequiredError("登录状态已失效")
    return stored.csrf_token
