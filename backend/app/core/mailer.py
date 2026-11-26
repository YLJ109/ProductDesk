"""邮件发送工具。

职责：根据验证码用途生成邮件，并通过 SMTP 发送。
不查询用户、不操作 Redis、不验证验证码、不设置登录 Cookie。
"""

import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal

from app.config import get_settings
from app.exceptions import MailDeliveryError


# 【修改】原 send_login_code 改为通用验证码发送函数。
def send_verification_code(email: str, code: str, *, purpose: Literal["login", "reset_password"]) -> None:
    """发送登录或重置密码验证码。

    email：经过 Schema 校验和规范化的收件邮箱。
    code：六位数字验证码原文，只用于邮件内容，不输出到日志。
    purpose：用途；login 表示登录，reset_password 表示重置密码。
    *：purpose 必须通过参数名传入，避免混淆。
    """

    # 检查验证码格式，避免调用方误传其他内容。
    # isascii：必须是 ASCII 字符；isdigit：必须全部为数字。
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        raise ValueError("验证码必须是六位英文数字")

    # 【新增】Literal 只提供类型提示，运行时仍要显式检查用途。
    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

    # 【新增】用途决定邮件文案。
    purpose_name = "登录" if purpose == "login" else "重置密码"

    # 读取 SMTP 配置；这里不写死邮箱账号或授权码。
    settings = get_settings()

    # EmailMessage：构造邮件，此时还没有连接邮件服务器。
    message = EmailMessage()

    # From：发件人，与 SMTP 登录账号保持一致。
    message["From"] = settings.smtp_user

    # To：收件人。
    message["To"] = email

    # 【修改】Subject：邮件标题，明确区分验证码用途。
    message["Subject"] = f"ProductDesk {purpose_name}验证码"

    # 【修改】set_content：设置纯文本正文。
    # \n 表示换行；UTF-8 用于正确显示中文。
    message.set_content(
        f"你的 ProductDesk {purpose_name}验证码是：{code}\n\n"
        f"此验证码仅用于{purpose_name}，有效期为 5 分钟，验证成功后立即失效。\n"
        "请勿向他人透露验证码。\n\n"
        "如果不是你本人操作，请忽略此邮件。\n",
        charset="utf-8",
    )

    # 创建 TLS 安全配置，验证邮件服务器证书和主机名。
    context = ssl.create_default_context()

    try:
        # SMTP_SSL：建立连接时就启用 TLS 加密。
        # host：邮件服务器地址。
        # port：端口，QQ 邮箱当前配置为 465。
        # timeout：超时，单位秒。
        # with：结束时自动关闭连接。
        with smtplib.SMTP_SSL(
            host=settings.smtp_host,
            port=settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            context=context,
        ) as server:
            # 使用完整邮箱和 SMTP 授权码登录。
            # get_secret_value：此时才取出 SecretStr 保存的授权码原文。
            server.login(
                settings.smtp_user,
                settings.smtp_password.get_secret_value(),
            )

            # send_message：将邮件提交给 SMTP 服务器。
            # from_addr、to_addrs 是实际投递使用的地址。
            refused = server.send_message(
                message,
                from_addr=settings.smtp_user,
                to_addrs=[email],
            )

            # 返回字典非空，表示有收件人被服务器拒绝。
            if refused:
                raise MailDeliveryError("邮件服务器拒绝收件地址")

    except (smtplib.SMTPException, OSError):
        # SMTPException：认证失败、邮件协议错误等。
        # OSError：连接失败、超时等网络问题。
        # 不把底层错误直接返回，避免泄露邮件配置。
        raise MailDeliveryError("验证码邮件发送失败，请稍后重试") from None