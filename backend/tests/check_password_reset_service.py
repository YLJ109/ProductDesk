"""密码重置业务验证：真实数据库/Redis；SMTP 替换，随机数据最终回滚清理。"""

from unittest.mock import patch
from uuid import uuid4

from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.auth.exceptions import LoginCodeCooldownError
from app.modules.auth.exceptions import LoginCodeInvalidError
from app.modules.auth.exceptions import LoginRequiredError
from app.integrations.exceptions import MailDeliveryError
from app.modules.auth.exceptions import PasswordLoginInvalidError
from app.core.config import get_settings
from app.integrations import email as mailer
from app.common.utils import security
from app.db.session import engine
from app.modules.auth.models.user import User
from app.core.redis_client import redis_client
from app.modules.auth.repositories import codes as codes_repository
from app.modules.auth.repositories import passwords as passwords_repository
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.auth.schemas.auth import (
    LoginCodeRequest,
    PasswordLoginRequest,
    PasswordResetRequest,
)
from app.modules.auth.services import codes as codes_service
from app.modules.auth.services import login as login_service
from app.modules.auth.services import password as password_service
from app.modules.auth.services import session as session_service


def main() -> None:
    marker = uuid4().hex
    emails = {name: f"reset-{name}-{marker}@example.com" for name in ("active", "disabled", "missing", "mailfail")}
    old_password, new_password = "Old-password-2026!", "New-password-2026!"
    keys = set()
    for email in emails.values():
        keys.update((codes_repository.cooldown_key(email), passwords_repository.password_failures_key(email)))
        for purpose in ("login", "reset_password"):
            keys.update(
                (
                    codes_repository.challenge_key(email, purpose=purpose),
                    codes_repository.attempts_key(email, purpose=purpose),
                )
            )
    checked = 0

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def expect_error(expected: type[Exception], operation, label: str) -> None:
        try:
            operation()
        except expected:
            check(True, label)
        else:
            raise AssertionError(label)

    def store_code(email: str, code: str, purpose: str) -> None:
        codes_repository.save_code_digest(
            redis_client, email, security.code_digest(email, code, purpose=purpose), purpose=purpose
        )

    try:
        with engine.connect() as connection:
            outer = connection.begin()
            try:
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    active_id, disabled_id = uuid4(), uuid4()
                    initial_hash = security.hash_password(old_password)
                    with session.begin():
                        session.add_all(
                            [
                                User(id=active_id, email=emails["active"], password_hash=initial_hash),
                                User(
                                    id=disabled_id,
                                    email=emails["disabled"],
                                    password_hash=initial_hash,
                                    status="disabled",
                                ),
                            ]
                        )
                    # 两个设备都持有重置前的会话。
                    tokens = [
                        sessions_repository.create_session(
                            redis_client, active_id, 1, ttl_seconds=get_settings().session_ttl_seconds
                        )
                        for _ in range(2)
                    ]
                    keys.update(sessions_repository.session_key(token) for token in tokens)
                    email = emails["active"]
                    store_code(email, "111111", "login")

                    # 真实邮件构造，SMTP 网络出口替换，绝不发送邮件。
                    with (
                        patch.object(mailer.smtplib, "SMTP_SSL") as smtp,
                        patch.object(security, "generate_code", return_value="222222"),
                    ):
                        smtp.return_value.__enter__.return_value.send_message.return_value = {}
                        codes_service.request_email_code(
                            redis_client, LoginCodeRequest(email=email), purpose="reset_password"
                        )
                        message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
                        check(
                            "重置密码" in str(message["Subject"]) and "重置密码" in message.get_content(),
                            "重置邮件标题与正文用途正确",
                        )
                    check(
                        redis_client.get(codes_repository.challenge_key(email, purpose="reset_password"))
                        == security.code_digest(email, "222222", purpose="reset_password"),
                        "重置摘要保存于独立用途",
                    )
                    expect_error(
                        LoginCodeCooldownError,
                        lambda: codes_service.request_email_code(
                            redis_client, LoginCodeRequest(email=email), purpose="login"
                        ),
                        "切换用途不能绕过发送冷却",
                    )

                    def reset(code="222222", password=new_password, target=email):
                        password_service.reset_password(
                            session, redis_client, PasswordResetRequest(email=target, code=code, password=password)
                        )

                    expect_error(LoginCodeInvalidError, lambda: reset(code="111111"), "登录验证码不能重置密码")
                    expect_error(ValueError, lambda: reset(password="12345678"), "纯数字新密码被拒绝")
                    check(
                        redis_client.exists(codes_repository.challenge_key(email, purpose="reset_password")) == 1,
                        "不合规密码不消耗重置验证码",
                    )
                    passwords_repository.record_password_failure(redis_client, email, ttl_seconds=60)
                    reset()
                    check(
                        passwords_repository.get_password_failures(redis_client, email) == 0, "重置成功清除密码失败计数"
                    )
                    with session.begin():
                        session.expire_all()
                        user = session.get(User, active_id)
                        check(user.session_version == 2, "会话版本原子加一")
                        check(
                            security.verify_password(new_password, user.password_hash)
                            and not security.verify_password(old_password, user.password_hash),
                            "仅新密码匹配更新后的哈希",
                        )
                    check(
                        redis_client.exists(codes_repository.challenge_key(email, purpose="login")) == 1,
                        "重置不消耗登录用途验证码",
                    )
                    expect_error(LoginCodeInvalidError, reset, "重置验证码成功后不能重复使用")
                    for token in tokens:
                        expect_error(
                            LoginRequiredError,
                            lambda token=token: session_service.get_current_user(session, redis_client, token),
                            "重置前设备会话失效",
                        )
                    expect_error(
                        PasswordLoginInvalidError,
                        lambda: login_service.authenticate_password(
                            session, redis_client, PasswordLoginRequest(email=email, password=old_password)
                        ),
                        "旧密码不能登录",
                    )
                    check(
                        login_service.authenticate_password(
                            session, redis_client, PasswordLoginRequest(email=email, password=new_password)
                        )
                        == active_id,
                        "新密码可用于密码登录",
                    )

                    for name in ("disabled", "missing"):
                        store_code(emails[name], "333333", "reset_password")
                        expect_error(
                            AccountUnavailableError,
                            lambda name=name: reset(code="333333", target=emails[name]),
                            f"{name} 账号不能重置",
                        )
                    with session.begin():
                        session.expire_all()
                        disabled = session.get(User, disabled_id)
                        check(
                            disabled.password_hash == initial_hash and disabled.session_version == 1,
                            "禁用账号密码和版本不变",
                        )
                        count = session.scalar(
                            select(func.count()).select_from(User).where(User.email == emails["missing"])
                        )
                        check(count == 0, "重置密码不会自动注册")

                    failed_email = emails["mailfail"]
                    store_code(failed_email, "444444", "login")
                    with patch.object(
                        mailer, "send_verification_code", side_effect=MailDeliveryError("simulated SMTP failure")
                    ):
                        expect_error(
                            MailDeliveryError,
                            lambda: codes_service.request_email_code(
                                redis_client, LoginCodeRequest(email=failed_email), purpose="reset_password"
                            ),
                            "邮件发送失败向上传播",
                        )
                    check(
                        not redis_client.exists(codes_repository.challenge_key(failed_email, purpose="reset_password"))
                        and redis_client.exists(codes_repository.challenge_key(failed_email, purpose="login")),
                        "发信失败仅清除本次重置摘要",
                    )
                    check(redis_client.ttl(codes_repository.cooldown_key(failed_email)) > 0, "发信失败仍保留冷却")

                    # 明确验证跨 Redis/PostgreSQL 的提交边界，不能误称共同回滚。
                    store_code(email, "555555", "reset_password")
                    with patch.object(
                        passwords_repository,
                        "clear_password_failures",
                        side_effect=RedisConnectionError("simulated cleanup failure"),
                    ):
                        expect_error(
                            RedisConnectionError,
                            lambda: reset(code="555555", password=old_password),
                            "数据库提交后 Redis 清理失败仍报告故障",
                        )
                    with session.begin():
                        session.expire_all()
                        user = session.get(User, active_id)
                        check(
                            user.session_version == 3 and security.verify_password(old_password, user.password_hash),
                            "Redis 清理失败不会回滚已提交的密码更新",
                        )
            finally:
                outer.rollback()
        with Session(engine) as session:
            count = session.scalar(select(func.count()).select_from(User).where(User.email.in_(list(emails.values()))))
            check(count == 0, "数据库测试数据已回滚")
    finally:
        try:
            redis_client.delete(*keys)
        finally:
            engine.dispose()
    print(f"密码重置业务验证通过：{checked} 项；未发送真实邮件，不包含 HTTP 或浏览器交互。")


if __name__ == "__main__":
    main()
