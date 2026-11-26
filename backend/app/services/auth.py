# dataclass：定义用于传递业务结果的数据对象。
from dataclasses import dataclass

# UUID：用户 ID 类型。
from uuid import UUID

from redis import Redis
from sqlalchemy.orm import Session

# 用户数据库操作：查找或自动创建账号。
from app.repositories import user as user_repository

# 首次设置密码凭证：给新账号签发短期、一次性凭证。
from app.repositories.password_setup import create_setup_ticket

# 登录请求：已经完成邮箱和六位验证码的格式校验。
from app.schemas.auth import LoginRequest

# 验证码业务操作：计算摘要，并一次性校验验证码。
from app.services.login_codes import verify_code


# 【新增】账号状态不允许登录。
class AccountUnavailableError(Exception):
    pass

@dataclass(frozen=True)
class EmailLoginPreparation:
    user_id: UUID
    needs_password: bool
    setup_ticket: str | None

def prepare_email_login(session: Session, client: Redis, data: LoginRequest) -> EmailLoginPreparation:
    email = verify_code(client,data,purpose="login")

    with session.begin():
        user = user_repository.get_or_create_email_user(session,email)

        if user.status != "active":
            raise AccountUnavailableError("账号状态不允许登录")

        user_id = user.id
        needs_password = user.password_hash is None

    setup_ticket = None

    if needs_password:
        setup_ticket = create_setup_ticket(client,user_id,ttl_seconds=300)

    return EmailLoginPreparation(user_id,needs_password,setup_ticket)