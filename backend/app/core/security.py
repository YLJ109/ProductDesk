"""安全计算工具：不访问数据库、不读写 Redis、不发送邮件。

新密码：8～20 个字符，至少包含一个英文字母或英文符号；不去除密码空格。
验证码摘要继续绑定用途、规范化邮箱和验证码，计算方式与重构前一致。
"""

import hashlib
import hmac
import secrets
from string import ascii_letters, punctuation
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.config import get_settings

# 共用算法配置；每次生成密码哈希时由库自动生成不同随机盐。
password_hasher = PasswordHasher()

# 一、密码规则与 Argon2id 哈希


def is_password_valid(password: str) -> bool:
    if not 8 <= len(password) <= 20:
        return False

    # any：只要有一个字符满足条件，就返回 True。
    # 空格不会被算作字母或符号，也不会被自动删除。
    return any(char in ascii_letters or char in punctuation for char in password)


def hash_password(password: str) -> str:
    # 8～20 位，至少包含一个英文字母或英文符号。
    if not is_password_valid(password):
        raise ValueError("密码须为 8～20 位，且至少包含一个英文字母或英文符号")

    return password_hasher.hash(password)


def verify_password(password: str, stored_hash: str) -> bool:
    # 使用同一套规则检查本次输入。
    if not is_password_valid(password):
        return False

    try:
        return password_hasher.verify(stored_hash, password)
    except VerifyMismatchError:
        return False


# 二、安全随机验证码与绑定用途的 HMAC 摘要


def generate_code() -> str:
    # randbelow：生成 [0, 1000000) 范围内的安全随机整数。
    # :06d：格式化为六位十进制字符串，不足时前面补 0。
    return f"{secrets.randbelow(1_000_000):06d}"


def code_digest(email_normalized: str, code: str, *, purpose: Literal["login", "reset_password"] = "login") -> str:
    # 构造无歧义消息；后续邮箱校验必须拒绝换行字符。
    if purpose not in ("login", "reset_password"):
        raise ValueError("不支持的验证码用途")

    # 将用途、邮箱、验证码一起绑定到摘要。
    # 相同邮箱和验证码，用途不同，计算结果也不同。
    message = f"{purpose}\n{email_normalized}\n{code}".encode("utf-8")

    secret = get_settings().auth_code_secret.get_secret_value()
    key = secret.encode("utf-8")

    return hmac.new(key, message, hashlib.sha256).hexdigest()
