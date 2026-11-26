# hashlib：提供 SHA-256 摘要算法。
# hmac：使用服务端密钥计算消息认证摘要。
import hashlib
import hmac
import secrets
from redis import Redis
from app.config import get_settings
from app.repositories import login_codes as login_code_repository
from app.schemas.auth import LoginCodeRequest, LoginRequest
from app.services.mailer import MailDeliveryError, send_login_code

def generate_code() -> str:
    # randbelow：生成 [0, 1000000) 范围内的安全随机整数。
    # :06d：格式化为六位十进制字符串，不足时前面补 0。
    return f"{secrets.randbelow(1_000_000):06d}"


def code_digest(email_normalized: str, code: str, *, purpose: login_code_repository.CodePurpose = "login") -> str:
    # 构造无歧义消息；后续邮箱校验必须拒绝换行字符。
    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

        # 将用途、邮箱、验证码一起绑定到摘要。
        # 相同邮箱和验证码，用途不同，计算结果也不同。
    message = f"{purpose}\n{email_normalized}\n{code}".encode("utf-8")

    secret = get_settings().auth_code_secret.get_secret_value()
    key = secret.encode("utf-8")

    return hmac.new(key, message, hashlib.sha256).hexdigest()

class LoginCodeInvalidError(Exception):
    pass

def verify_code(client: Redis, data: LoginRequest, *, purpose: login_code_repository.CodePurpose = "login") -> str:
    email = str(data.email)

    candidate_digest = code_digest(email, data.code, purpose=purpose)

    result = login_code_repository.verify_code_digest(
        client,
        email,
        candidate_digest,
        purpose=purpose,
    )

    if result != "ok":
        raise LoginCodeInvalidError("验证码错误或已失效，请重新获取验证码")

    return email


# 申请过于频繁的业务异常。
class LoginCodeCooldownError(Exception):
    pass


# 组织一次完整的验证码发送流程。
def request_login_code(client: Redis, data: LoginCodeRequest) -> None:
    # Schema 已经完成邮箱格式校验和小写规范化。
    email = str(data.email)

    # 先申请发送名额；同一邮箱 60 秒内只允许取得一次。
    token = login_code_repository.acquire_send_slot(client, email, cooldown_seconds=60)

    if token is None:
        raise LoginCodeCooldownError("验证码申请过于频繁，请稍后重试")

    # 生成验证码原文，再计算与邮箱绑定的 HMAC 摘要。
    code = generate_code()
    digest = code_digest(email, code)

    # 先保存摘要，再发送邮件。
    # Redis 保存失败时函数会直接报错，不继续发邮件，
    # 避免用户收到一个无法校验的验证码。
    login_code_repository.save_code_digest(client, email, digest, ttl_seconds=300)

    try:
        # 原文只交给邮件发送函数，不写入日志或接口响应。
        send_login_code(email, code)

    except MailDeliveryError:
        # 邮件提交失败，清理本次摘要，避免留下无效验证码。
        login_code_repository.discard_code_digest(client, email, digest)

        # raise 不带参数：把当前异常继续交给上层处理。
        raise
