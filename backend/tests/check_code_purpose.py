from uuid import uuid4

from app.common.utils.security import code_digest
from app.modules.auth.exceptions import LoginCodeInvalidError
from app.core.redis_client import redis_client
from app.modules.auth.repositories.codes import attempts_key, challenge_key, save_code_digest
from app.modules.auth.schemas.auth import LoginRequest
from app.modules.auth.services.codes import verify_code


def main() -> None:
    # 随机邮箱隔离测试数据；固定数字仅用于测试。
    email = f"check-{uuid4().hex}@example.com"
    data = LoginRequest(email=email, code="012345")

    login_digest = code_digest(email, data.code, purpose="login")
    reset_digest = code_digest(email, data.code, purpose="reset_password")

    try:
        # 即使邮箱和数字相同，不同用途的摘要也应不同。
        assert login_digest != reset_digest
        print("摘要用途绑定验证通过")

        save_code_digest(redis_client, email, login_digest, purpose="login")

        # 只有登录验证码时，不能用它进行密码重置。
        try:
            verify_code(redis_client, data, purpose="reset_password")
        except LoginCodeInvalidError:
            pass
        else:
            raise AssertionError("登录验证码被错误地用于重置密码")

        # 错误用途的校验不能消耗登录验证码。
        assert redis_client.get(challenge_key(email, purpose="login")) == login_digest
        print("登录验证码不能用于重置密码验证通过")

        # 两种用途的数据可以同时存在。
        save_code_digest(redis_client, email, reset_digest, purpose="reset_password")

        # 重置用途验证成功，不影响登录用途。
        assert verify_code(redis_client, data, purpose="reset_password") == email
        assert redis_client.get(challenge_key(email, purpose="login")) == login_digest

        assert verify_code(redis_client, data, purpose="login") == email
        print("两种用途独立校验和消耗验证通过")

    finally:
        try:
            # 只删除本次随机邮箱对应的测试键。
            for purpose in ("login", "reset_password"):
                redis_client.delete(
                    challenge_key(email, purpose=purpose),
                    attempts_key(email, purpose=purpose),
                )
        finally:
            redis_client.close()


if __name__ == "__main__":
    main()
