"""邮件发送工具。"""

import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal

from app.config import get_settings
from app.exceptions import MailDeliveryError


def send_verification_code(email: str, code: str, *, purpose: Literal["login", "reset_password"]) -> None:
    """发送登录或重置密码验证码。"""

    if len(code) != 6 or not code.isascii() or not code.isdigit():
        raise ValueError("验证码必须是六位英文数字")

    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

    purpose_name = "登录" if purpose == "login" else "重置密码"

    settings = get_settings()

    message = EmailMessage()

    message["From"] = settings.smtp_user

    message["To"] = email

    message["Subject"] = f"ProductDesk {purpose_name}验证码"

    message.set_content(
        f"你的 ProductDesk {purpose_name}验证码是：{code}\n\n"
        f"此验证码仅用于{purpose_name}，有效期为 {settings.auth_code_ttl_seconds} 秒，验证成功后立即失效。\n"
        "请勿向他人透露验证码。\n\n"
        "如果不是你本人操作，请忽略此邮件。\n",
        charset="utf-8",
    )

    context = ssl.create_default_context()

    try:
        with smtplib.SMTP_SSL(
            host=settings.smtp_host,
            port=settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            context=context,
        ) as server:
            server.login(
                settings.smtp_user,
                settings.smtp_password.get_secret_value(),
            )

            refused = server.send_message(
                message,
                from_addr=settings.smtp_user,
                to_addrs=[email],
            )

            if refused:
                raise MailDeliveryError("邮件服务器拒绝收件地址")

    except (smtplib.SMTPException, OSError):
        raise MailDeliveryError("验证码邮件发送失败，请稍后重试") from None
