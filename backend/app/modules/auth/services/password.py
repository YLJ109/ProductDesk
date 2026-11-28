"""首次设置密码与密码重置。"""

from uuid import UUID

from redis import Redis
from sqlalchemy.orm import Session

from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.auth.exceptions import PasswordPolicyError
from app.modules.auth.exceptions import PasswordSetupNotAllowedError
from app.modules.auth.exceptions import PasswordSetupTicketError
from app.common.utils import security
from app.modules.auth.repositories import user as user_repository
from app.modules.auth.repositories import passwords as passwords_repository
from app.modules.auth.schemas.auth import (
    LoginRequest,
    PasswordResetRequest,
)
from app.modules.auth.services.codes import verify_code


def complete_password_setup(session: Session, client: Redis, ticket: str, password: str) -> UUID:
    """凭证绑定用户；仅允许正常且没有密码的账号首次保存密码哈希。"""
    if not security.is_password_valid(password):
        raise PasswordPolicyError("密码须为 8~20位,且至少包含英文字母或英文符号")

    user_id = passwords_repository.consume_setup_ticket(client, ticket)

    if user_id is None:
        raise PasswordSetupTicketError("设置密码凭证已失效,请重新验证邮箱")

    password_hash = security.hash_password(password)

    with session.begin():
        updated_id = user_repository.set_initial_password(session, user_id, password_hash)

        if updated_id is None:
            raise PasswordSetupNotAllowedError("账号当前状态不允许首次设置密码，请重新登录")

    return updated_id


def reset_password(session: Session, client: Redis, data: PasswordResetRequest) -> None:
    password = data.password.get_secret_value()

    if not security.is_password_valid(password):
        raise PasswordPolicyError("密码须为 8～20 位，且至少包含一个英文字母或英文符号")

    verification = LoginRequest(
        email=data.email,
        code=data.code,
    )

    email = verify_code(client, verification, purpose="reset_password")

    password_hash = security.hash_password(password)

    with session.begin():
        updated_id = user_repository.reset_password_by_email(
            session,
            email,
            password_hash,
        )

        if updated_id is None:
            raise AccountUnavailableError("账号当前无法重置密码")

    # 数据库已经提交；Redis 清理失败不代表密码未更新。
    passwords_repository.clear_password_failures(client, email)
