from app.common.utils.security import hash_password, is_password_valid, verify_password


def main() -> None:
    # 仅用于测试的字符串，不要替换为真实账号密码。
    password = "ProductDesk-2026"

    # 验证 8～20 位边界，以及至少包含一个英文字母或英文符号的规则。
    assert not is_password_valid("12345678")
    assert is_password_valid("1234567!")
    assert is_password_valid("a" * 8)
    assert is_password_valid("a" * 20)
    assert not is_password_valid("a" * 7)
    assert not is_password_valid("a" * 21)

    first_hash = hash_password(password)
    second_hash = hash_password(password)

    # 相同密码使用不同随机盐，因此生成的哈希应当不同。
    assert first_hash != second_hash
    assert first_hash.startswith("$argon2id$")
    print("Argon2id 哈希和随机盐验证通过")

    # 两个不同的哈希，都可以验证同一个正确密码。
    assert verify_password(password, first_hash)
    assert verify_password(password, second_hash)
    assert not verify_password("Wrong-password-2026", first_hash)
    print("正确密码通过、错误密码拒绝验证通过")

    # 密码末尾的空格不能被静默删除。
    assert not verify_password(password + " ", first_hash)
    print("密码空格保留验证通过")

    try:
        hash_password("short")
    except ValueError:
        print("过短密码拒绝验证通过")
    else:
        raise AssertionError("过短密码没有被拒绝")


if __name__ == "__main__":
    main()
