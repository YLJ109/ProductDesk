# 【新增】PasswordHasher：生成和验证密码哈希的工具。
from argon2 import PasswordHasher

# 【新增】VerifyMismatchError：密码与哈希不匹配时抛出的异常。
from argon2.exceptions import VerifyMismatchError
from string import ascii_letters, punctuation

password_hasher = PasswordHasher()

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