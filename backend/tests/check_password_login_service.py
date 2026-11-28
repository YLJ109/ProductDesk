"""密码登录业务验证：真实数据库、Redis 和 Argon2；随机数据最终清理，不发邮件。"""

from unittest.mock import patch
from uuid import uuid4

from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.auth.exceptions import HumanVerificationRequiredError
from app.modules.auth.exceptions import PasswordLoginInvalidError
from app.core.config import get_settings
from app.common.utils import security
from app.db.session import engine
from app.modules.auth.models.user import User
from app.core.redis_client import redis_client
from app.modules.auth.repositories import passwords as passwords_repository
from app.modules.auth.schemas.auth import PasswordLoginRequest
from app.modules.auth.services.login import authenticate_password


def main() -> None:
    marker = uuid4().hex
    emails = {name: f"pw-{name}-{marker}@example.com" for name in ("active", "disabled", "pending", "missing")}
    password = "Check-password-2026!"
    stored_hash = security.hash_password(password)
    settings = get_settings()
    assert settings.password_failure_limit == 3, "本项目约定三次失败后要求人机验证，请核对配置"
    checks = 0

    def check(condition: bool, message: str) -> None:
        nonlocal checks
        assert condition, message
        checks += 1
        print(f"PASS {checks}: {message}")

    try:
        with engine.connect() as connection:
            # Service 自己管理事务；保存点使其提交不会提交最外层测试事务。
            outer = connection.begin()
            try:
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    active_id = uuid4()
                    with session.begin():
                        session.add_all(
                            [
                                User(id=active_id, email=emails["active"], password_hash=stored_hash, status="active"),
                                User(email=emails["disabled"], password_hash=stored_hash, status="disabled"),
                                User(email=emails["pending"], password_hash=None, status="active"),
                            ]
                        )

                    def attempt(email: str, supplied: str = password):
                        data = PasswordLoginRequest(email=email, password=supplied)
                        return authenticate_password(session, redis_client, data)

                    def expect_error(email: str, supplied: str, expected: type[Exception]) -> None:
                        try:
                            attempt(email, supplied)
                        except expected as exc:
                            check(bool(str(exc)), f"按预期拒绝：{expected.__name__}")
                        else:
                            raise AssertionError(f"应抛出 {expected.__name__}")

                    check(attempt(emails["active"].upper()) == active_id, "正确密码及邮箱大小写标准化")
                    expect_error(emails["active"], "Wrong-password-2026!", PasswordLoginInvalidError)
                    check(
                        passwords_repository.get_password_failures(redis_client, emails["active"]) == 1,
                        "错误密码记录一次失败",
                    )
                    check(attempt(emails["active"]) == active_id, "一次失败后仍可使用正确密码登录")
                    check(
                        passwords_repository.get_password_failures(redis_client, emails["active"]) == 0,
                        "成功后清除失败次数",
                    )

                    for name in ("missing", "pending", "disabled"):
                        expect_error(emails[name], password, PasswordLoginInvalidError)
                    # 即使输入恰好等于占位密码，不存在的用户也不能取得身份。
                    expect_error(emails["missing"], "Dummy-login-2026!", PasswordLoginInvalidError)
                    with session.begin():
                        count = session.scalar(
                            select(func.count()).select_from(User).where(User.email == emails["missing"])
                        )
                    check(count == 0, "密码登录不会自动注册")

                    for number in (1, 2, 3):
                        expected = (
                            HumanVerificationRequiredError if number == 3 else PasswordLoginInvalidError
                        )
                        expect_error(emails["active"], "Wrong-password-2026!", expected)
                    check(
                        passwords_repository.get_password_failures(redis_client, emails["active"]) == 3,
                        "第三次失败保留次数",
                    )
                    remaining = redis_client.ttl(passwords_repository.password_failures_key(emails["active"]))
                    check(0 < remaining <= settings.password_failure_ttl_seconds, "失败记录具有有效期")
                    # 达到阈值后，即便密码正确，也必须先通过人机验证。
                    with patch("app.common.utils.security.verify_password") as verify:
                        expect_error(emails["active"], password, HumanVerificationRequiredError)
                        check(not verify.called, "达到阈值后不继续校验密码")

                    # 基础设施故障必须向上传播，不能误报为邮箱或密码错误。
                    with patch(
                        "app.modules.auth.repositories.passwords.get_password_failures",
                        side_effect=RedisConnectionError("simulated Redis outage"),
                    ):
                        expect_error(emails["active"], password, RedisConnectionError)
            finally:
                outer.rollback()

        with Session(engine) as session:
            count = session.scalar(select(func.count()).select_from(User).where(User.email.in_(list(emails.values()))))
            check(count == 0, "测试数据库数据已回滚")
    finally:
        try:
            for email in emails.values():
                passwords_repository.clear_password_failures(redis_client, email)
        finally:
            engine.dispose()

    print(f"密码登录业务验证通过：{checks} 项；不包含 HTTP、浏览器或人机验证服务。")


if __name__ == "__main__":
    main()
