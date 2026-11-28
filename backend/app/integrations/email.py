"""邮件发送工具。"""

import smtplib
import ssl
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Literal

from app.core.config import get_settings
from app.integrations.exceptions import MailDeliveryError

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

    _send_message(message, email)  # 邮件内容准备好后，交给公共发送函数


def send_workspace_invitation(email: str, *, invitation_url: str, expires_at: datetime) -> None:
    """发送工作空间邀请链接。"""
    settings = get_settings()
    deadline = expires_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")  # 明确截止时间的时区

    message = EmailMessage()
    message["From"] = settings.smtp_user
    message["To"] = email
    message["Subject"] = "产品工作台：工作空间邀请"
    message.set_content(
        "你收到了一份工作空间邀请。\n\n"
        "请使用本邮箱登录产品工作台，再打开以下链接确认加入：\n"
        f"{invitation_url}\n\n"
        f"邀请截止时间：{deadline}\n"
        "邀请接受成功后立即失效，请勿转发此链接。\n\n"
        "如果你不认识邀请人，可以忽略此邮件。\n",
        charset="utf-8",
    )
    _send_message(message, email)


def _send_message(message: EmailMessage, email: str) -> None:
    """通过 SMTP 发送邮件，统一处理连接和投递异常。"""

    settings = get_settings()
    context = ssl.create_default_context()  # 使用系统信任的证书验证邮件服务器

    try:
        with smtplib.SMTP_SSL(
            host=settings.smtp_host,
            port=settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            context=context,
        ) as server:
            server.login(settings.smtp_user, settings.smtp_password.get_secret_value())

            refused = server.send_message(
                message,
                from_addr=settings.smtp_user,
                to_addrs=[email],
            )

            if refused:
                raise MailDeliveryError("邮件服务器拒绝收件地址")

    except (smtplib.SMTPException, OSError):
        raise MailDeliveryError("邮件发送失败，请稍后重试") from None
