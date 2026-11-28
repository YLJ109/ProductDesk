"""首次设置密码的真实数据库与 Redis 验证；数据库最终回滚，不发送邮件。"""

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.utils.security import verify_password
from app.db.session import engine
from app.modules.auth.exceptions import PasswordSetupNotAllowedError
from app.modules.auth.exceptions import PasswordSetupTicketError
from app.modules.auth.models.user import User
from app.core.redis_client import redis_client
from app.modules.auth.repositories.passwords import create_setup_ticket, setup_ticket_key
from app.modules.auth.services.password import complete_password_setup


def main() -> None:
    # 只清理本次签发的测试凭证，绝不清空 Redis。
    keys: list[str] = []
    marker = uuid4().hex

    def issue(user_id):
        ticket = create_setup_ticket(redis_client, user_id)
        keys.append(setup_ticket_key(ticket))
        return ticket

    try:
        with engine.connect() as connection:
            # 外层事务保护测试数据；业务层事务使用保存点。
            # 这验证业务分支，不代表独立连接提交或真实并发测试。
            outer = connection.begin()
            try:
                with Session(
                    bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
                ) as session:
                    user_id, disabled_id = uuid4(), uuid4()
                    with session.begin():
                        session.add_all(
                            [
                                User(id=user_id, email=f"setup-{marker}@example.com"),
                                User(id=disabled_id, email=f"disabled-{marker}@example.com", status="disabled"),
                            ]
                        )

                    ticket = issue(user_id)
                    # 不合格密码不能消耗有效凭证。
                    try:
                        complete_password_setup(session, redis_client, ticket, "12345678")
                    except ValueError:
                        pass
                    else:
                        raise AssertionError("纯数字密码未被拒绝")
                    assert redis_client.exists(setup_ticket_key(ticket))
                    print("密码不合格时保留凭证验证通过")

                    assert complete_password_setup(session, redis_client, ticket, "ProductDesk-2026") == user_id
                    # 直接查询字段，避免身份映射缓存掩盖数据库实际结果。
                    with session.begin():
                        original_hash = session.scalar(select(User.password_hash).where(User.id == user_id))
                    assert original_hash and verify_password("ProductDesk-2026", original_hash)
                    print("首次设置密码与哈希保存验证通过")

                    try:
                        complete_password_setup(session, redis_client, ticket, "Another-pass-2026")
                    except PasswordSetupTicketError:
                        pass
                    else:
                        raise AssertionError("已使用凭证未被拒绝")
                    print("凭证重复使用拒绝验证通过")

                    # 即使取得另一个凭证，也不能覆盖已有密码。
                    try:
                        complete_password_setup(session, redis_client, issue(user_id), "Another-pass-2026")
                    except PasswordSetupNotAllowedError:
                        pass
                    else:
                        raise AssertionError("已有密码被允许覆盖")
                    with session.begin():
                        assert session.scalar(select(User.password_hash).where(User.id == user_id)) == original_hash
                    print("已有密码不能覆盖验证通过")

                    try:
                        complete_password_setup(session, redis_client, issue(disabled_id), "ProductDesk-2026")
                    except PasswordSetupNotAllowedError:
                        pass
                    else:
                        raise AssertionError("禁用账号被允许设置密码")
                    with session.begin():
                        assert session.scalar(select(User.password_hash).where(User.id == disabled_id)) is None
                    print("禁用账号拒绝验证通过")
            finally:
                outer.rollback()

            # 外层回滚后，通过同一连接确认测试账号已不存在。
            assert connection.scalar(select(User.id).where(User.email == f"setup-{marker}@example.com")) is None
            assert connection.scalar(select(User.id).where(User.email == f"disabled-{marker}@example.com")) is None
            print("测试账号回滚清理验证通过")
    finally:
        try:
            if keys:
                redis_client.delete(*keys)
        finally:
            redis_client.close()
            engine.dispose()


if __name__ == "__main__":
    main()
