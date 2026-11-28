"""邮箱登录、密码登录与自动注册。"""

from dataclasses import dataclass
from uuid import UUID

from redis import Redis
from sqlalchemy.orm import Session

from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.auth.exceptions import HumanVerificationRequiredError
from app.modules.auth.exceptions import PasswordLoginInvalidError
from app.core.config import get_settings
from app.common.utils import security
from app.modules.auth.repositories import user as user_repository
from app.modules.auth.repositories import challenges as challenges_repository
from app.modules.auth.repositories import passwords as passwords_repository
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.auth.schemas.auth import (
    LoginRequest,
    PasswordLoginRequest,
)
from app.modules.auth.services.codes import verify_code

# 不存在的账号也执行哈希校验，减小耗时差异。
_DUMMY_PASSWORD_HASH = security.hash_password("Dummy-login-2026!")


@dataclass(frozen=True)
class EmailLoginPreparation:
    user_id: UUID
    needs_password: bool
    setup_ticket: str | None


def prepare_email_login(session: Session, client: Redis, data: LoginRequest) -> EmailLoginPreparation:
    """邮箱验证后查找或创建账号；返回用户 ID 和是否需要设置密码。"""
    email = verify_code(client, data, purpose="login")

    with session.begin():
        user = user_repository.get_or_create_email_user(session, email)

        if user.status != "active":
            raise AccountUnavailableError("账号状态不允许登录")

        user_id = user.id
        needs_password = user.password_hash is None

    setup_ticket = None

    if needs_password:
        setup_ticket = passwords_repository.create_setup_ticket(
            client, user_id, ttl_seconds=get_settings().password_setup_ttl_seconds
        )

    return EmailLoginPreparation(user_id, needs_password, setup_ticket)


def authenticate_password(
    session: Session, client: Redis, data: PasswordLoginRequest, *, prelogin_token: str = ""
) -> UUID:
    settings = get_settings()
    email = str(data.email)

    failures = passwords_repository.get_password_failures(client, email)

    verified = False
    # 票据一次性消费；失败计数已过期时也必须验证。
    if data.verification_token is not None:
        if sessions_repository.get_prelogin_csrf(client, prelogin_token) is None:
            raise HumanVerificationRequiredError("预登录状态已失效，请重新验证")
        binding = challenges_repository.human_binding(email, prelogin_token)
        verified = challenges_repository.consume_human_ticket(
            client, data.verification_token.get_secret_value(), binding
        )
        if not verified:
            raise HumanVerificationRequiredError("验证凭证已失效，请重新验证")

    if failures >= settings.password_failure_limit and not verified:
        raise HumanVerificationRequiredError("请先完成人机验证")

    with session.begin():
        user = user_repository.get_user_by_email(session, email)

        user_id = user.id if user is not None else None
        stored_hash = user.password_hash if user is not None else None
        is_active = user is not None and user.status == "active"

    hash_to_check = stored_hash if stored_hash is not None else _DUMMY_PASSWORD_HASH

    password_matches = security.verify_password(
        data.password.get_secret_value(),
        hash_to_check,
    )

    if user_id is None or stored_hash is None or not is_active or not password_matches:
        attempts = passwords_repository.record_password_failure(
            client,
            email,
            ttl_seconds=settings.password_failure_ttl_seconds,
        )

        if attempts >= settings.password_failure_limit:
            raise HumanVerificationRequiredError("请先完成人机验证")

        raise PasswordLoginInvalidError("邮箱或密码错误")

    passwords_repository.clear_password_failures(client, email)

    return user_id
