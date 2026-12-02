"""在 P8 隔离 PostgreSQL 的临时 schema 中验证初始化原子性和并发。"""

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.platform.models import PlatformAuditLog
from app.modules.platform.service import bootstrap_admin


def main() -> None:
    """只清理本次随机 schema，保留现有账号和审计。"""
    if os.getenv("PLATFORM_TEST_ISOLATED") != "1" or get_settings().db_host != "postgres":
        raise SystemExit("仅允许在 productdesk-p8 隔离容器运行。")
    subprocess.run(["alembic", "upgrade", "head"], check=True)
    schema = "p8_bootstrap_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_engine = engine.execution_options(schema_translate_map={None: schema})
    try:
        User.__table__.create(test_engine)
        PlatformAuditLog.__table__.create(test_engine)
        ids = [uuid4(), uuid4()]
        with Session(test_engine) as session, session.begin():
            session.add_all([User(id=value, email=f"{value}@example.com", password_hash="test-only") for value in ids])

        def fail_audit(*_args):
            raise RuntimeError("injected audit failure")

        event.listen(PlatformAuditLog, "before_insert", fail_audit)
        try:
            with Session(test_engine) as session:
                try:
                    bootstrap_admin(session, ids[0], "回滚测试")
                except RuntimeError as exc:
                    assert str(exc) == "injected audit failure"
                else:
                    raise AssertionError("故障未触发")
        finally:
            event.remove(PlatformAuditLog, "before_insert", fail_audit)
        with Session(test_engine) as session:
            user = session.get(User, ids[0])
            assert not user.is_platform_admin and user.session_version == 1
            assert session.scalar(select(func.count(PlatformAuditLog.id))) == 0
        print("PASS: 审计写入失败，授权及会话版本一同回滚")

        barrier = Barrier(2)

        def attempt(user_id):
            with Session(test_engine) as session:
                barrier.wait(timeout=10)
                try:
                    bootstrap_admin(session, user_id, "并发初始化测试")
                    return "created"
                except ValueError as exc:
                    assert str(exc) == "已存在平台管理员，不能重复初始化"
                    return "rejected"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ids))
        assert sorted(results) == ["created", "rejected"], results
        with Session(test_engine) as session, session.begin():
            admins = session.scalars(select(User).where(User.is_platform_admin.is_(True))).all()
            assert len(admins) == 1 and admins[0].session_version == 2
            logs = session.scalars(select(PlatformAuditLog)).all()
            assert len(logs) == 1 and logs[0].target_user_id == admins[0].id
            assert logs[0].actor_id is None and logs[0].action == "platform.bootstrap"
            admins[0].status = "disabled"
        with Session(test_engine) as session:
            try:
                bootstrap_admin(session, ids[0], "已有禁用管理员")
            except ValueError:
                pass
            else:
                raise AssertionError("禁用管理员被错误忽略")
        print("PASS: 并发仅一次成功且仅一条审计；禁用管理员也阻止重复初始化")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次随机测试 schema")


if __name__ == "__main__":
    main()
