"""安全计算工具：不访问数据库、不读写 Redis、不发送邮件。"""

import hashlib
import hmac
import secrets
from string import ascii_letters, punctuation
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import get_settings

password_hasher = PasswordHasher()


def is_password_valid(password: str) -> bool:
    if not 8 <= len(password) <= 20:
        return False

    return any(char in ascii_letters or char in punctuation for char in password)


def hash_password(password: str) -> str:
    if not is_password_valid(password):
        raise ValueError("密码须为 8～20 位，且至少包含一个英文字母或英文符号")

    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    if not is_password_valid(password):
        return False

    try:
        return password_hasher.verify(stored_hash, password)
    except VerifyMismatchError:
        return False


def generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def code_digest(email_normalized: str, code: str, *, purpose: Literal["login", "reset_password"] = "login") -> str:
    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

    message = f"{purpose}\n{email_normalized}\n{code}".encode("utf-8")

    secret = get_settings().auth_code_secret.get_secret_value()
    key = secret.encode("utf-8")

    return hmac.new(key, message, hashlib.sha256).hexdigest()


def generate_invitation_token() -> str:
    """生成放入邀请链接的随机凭证。"""
    return secrets.token_urlsafe(32)  # 使用 32 个随机字节，生成适合放入网址的字符串


def invitation_token_digest(token: str) -> str:
    """计算邀请凭证摘要，供数据库保存和查询。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()  # 返回 64 位十六进制摘要
