"""邮箱验证码业务。"""

from redis import Redis

from app.modules.auth.exceptions import LoginCodeCooldownError
from app.modules.auth.exceptions import LoginCodeInvalidError
from app.integrations.exceptions import MailDeliveryError
from app.core.config import get_settings
from app.integrations import email as mailer
from app.common.utils import security
from app.modules.auth.repositories import codes as codes_repository
from app.modules.auth.schemas.auth import (
    LoginCodeRequest,
    LoginRequest,
)


def request_email_code(client: Redis, data: LoginCodeRequest, *, purpose: codes_repository.CodePurpose) -> None:
    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

    email = str(data.email)

    token = codes_repository.acquire_send_slot(
        client, email, cooldown_seconds=get_settings().auth_code_cooldown_seconds
    )

    if token is None:
        raise LoginCodeCooldownError("验证码申请过于频繁，请稍后重试")

    code = security.generate_code()

    digest = security.code_digest(email, code, purpose=purpose)

    codes_repository.save_code_digest(
        client,
        email,
        digest,
        ttl_seconds=get_settings().auth_code_ttl_seconds,
        purpose=purpose,
    )

    try:
        mailer.send_verification_code(email, code, purpose=purpose)

    except MailDeliveryError:
        codes_repository.discard_code_digest(
            client,
            email,
            digest,
            purpose=purpose,
        )
        raise


def verify_code(client: Redis, data: LoginRequest, *, purpose: codes_repository.CodePurpose = "login") -> str:
    """核验指定用途验证码；成功返回规范化邮箱，失败抛业务异常。"""
    email = str(data.email)

    candidate_digest = security.code_digest(email, data.code, purpose=purpose)

    result = codes_repository.verify_code_digest(
        client,
        email,
        candidate_digest,
        max_attempts=get_settings().auth_code_max_attempts,
        purpose=purpose,
    )

    if result != "ok":
        raise LoginCodeInvalidError("验证码错误或已失效，请重新获取验证码")

    return email
