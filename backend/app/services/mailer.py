# smtplib：Python 自带的 SMTP 邮件发送库。
import smtplib

# ssl：创建安全连接配置，校验服务器证书。
import ssl

# EmailMessage：构建邮件标题、发件人、收件人和正文。
from email.message import EmailMessage

# 读取本机邮件服务器配置。
from app.config import get_settings


# 邮件发送失败的业务异常，供后续接口统一处理。
class MailDeliveryError(Exception):
    pass


# 向指定邮箱发送六位登录验证码。
def send_login_code(email: str, code: str) -> None:
    # email：经过 Schema 校验和规范化的收件邮箱。
    # code：服务端生成的验证码原文，仅用于邮件正文。
    # 防止调用时误传格式不正确的验证码。
    if len(code) != 6 or not code.isascii() or not code.isdigit():
        raise ValueError("验证码必须是六位英文数字")

    settings = get_settings()

    # 创建邮件对象；这里只组装内容，还没有连接邮件服务器。
    message = EmailMessage()

    # From（发件人）：与登录 SMTP 服务的邮箱保持一致。
    message["From"] = settings.smtp_user

    # To（收件人）：用户申请登录时填写的邮箱。
    message["To"] = email

    # Subject（主题）：收件箱中显示的邮件标题。
    message["Subject"] = "ProductDesk 登录验证码"

    # set_content：设置纯文本正文，并使用 UTF-8 编码。
    message.set_content(
        f"你的 ProductDesk 登录验证码是：{code}\n\n"
        "验证码有效期为 5 分钟，验证成功后立即失效。\n"
        "请勿向他人透露验证码。\n\n"
        "如果不是你本人操作，请忽略此邮件。\n",
        charset="utf-8",
    )

    # 创建默认的安全配置，启用服务器证书和主机名校验。
    context = ssl.create_default_context()

    try:
        # SMTP_SSL：从建立连接开始就使用 TLS 加密。
        # host：服务器地址；port：端口；timeout：超时秒数。
        # with：退出时自动关闭连接。
        with smtplib.SMTP_SSL(
            host=settings.smtp_host,
            port=settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            context=context,
        ) as server:
            # login：使用完整邮箱和 SMTP 授权码登录。
            # 只在调用登录方法时取出 SecretStr 中的原始授权码。
            server.login(settings.smtp_user, settings.smtp_password.get_secret_value())

            # send_message：提交邮件。
            # 显式指定实际投递使用的发件人和收件人。
            refused = server.send_message(
                message,
                from_addr=settings.smtp_user,
                to_addrs=[email],
            )

            # 返回字典非空，表示有收件人被服务器拒绝。
            if refused:
                raise MailDeliveryError("邮件服务器拒绝收件地址")

    except (smtplib.SMTPException, OSError):
        # SMTPException：认证失败、服务器拒绝等邮件协议错误。
        # OSError：连接失败、超时等网络错误。
        # 不把底层异常内容直接暴露给接口，避免泄露邮件配置信息。
        raise MailDeliveryError("验证码邮件发送失败，请稍后重试") from None