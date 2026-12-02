"""隔离 PostgreSQL 验证到期边界与数据库强制只读。"""

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import model_registry  # noqa: F401
from app.db.base import Base
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.conversations.models.model_call import ModelCallRecord
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.platform.models import PlatformAuditLog
from app.modules.workspaces.models.workspace import Workspace
from scripts.report_retention import collect_report


def main():
    """所有写操作只发生在本次随机测试 schema。"""
    if os.getenv("PLATFORM_TEST_ISOLATED") != "1" or get_settings().db_host != "postgres":
        raise SystemExit("仅允许在 productdesk-p8 隔离容器运行")
    schema = "p8_retention_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_engine = engine.execution_options(schema_translate_map={None: schema})
    try:
        Base.metadata.create_all(test_engine)
        uid, wid, kid, cid, mid = [uuid4() for _ in range(5)]
        now = datetime(2026, 12, 2, tzinfo=UTC)
        with Session(test_engine) as session, session.begin():
            session.add(User(id=uid, email="retention@example.com", password_hash="test-only"))
            session.flush()
            session.add(Workspace(id=wid, owner_id=uid, name="保留策略隔离验收"))
            session.flush()
            session.add(KnowledgeBase(id=kid, workspace_id=wid, name="测试库"))
            session.flush()
            session.add(Conversation(id=cid, workspace_id=wid, knowledge_base_id=kid, created_by=uid, mode="knowledge"))
            session.flush()
            session.add(Message(id=mid, conversation_id=cid, request_id=uuid4(), position=1, role="assistant"))
            session.flush()
            for offset in (-1, 0, 1):
                session.add(
                    ModelCallRecord(
                        message_id=mid,
                        workspace_id=wid,
                        run_id=uuid4(),
                        provider="test",
                        model="offline",
                        status="completed",
                        duration_ms=1,
                        created_at=now - timedelta(days=90) + timedelta(microseconds=offset),
                    )
                )
                session.add(
                    PlatformAuditLog(
                        target_user_id=uid,
                        action="test",
                        reason="不得出现在报告中",
                        changes={},
                        created_at=now - timedelta(days=365) + timedelta(microseconds=offset),
                    )
                )

        def report():
            with Session(test_engine) as session:
                return collect_report(session, now=now, usage_days=90, audit_days=365)

        result = report()
        for table in result["tables"].values():
            assert table["total_records"] == 3 and table["candidate_records"] == 1, table
        assert "不得出现在报告中" not in str(result)
        print("PASS: 两张表的阈值前/等于/阈值后边界正确，报告无账号或正文")
        attempted = []

        def attempt_write(connection, cursor, statement, parameters, context, executemany):
            if statement.startswith("SELECT count(") and not attempted:
                attempted.append(True)
                # 仅尝试删除本次测试夹具；数据库必须拒绝并回滚。
                cursor.execute(f'DELETE FROM "{schema}".platform_audit_logs')

        event.listen(test_engine, "before_cursor_execute", attempt_write)
        try:
            try:
                report()
            except Exception as exc:
                original = getattr(exc, "orig", exc)
                assert getattr(original, "sqlstate", None) == "25006", type(exc).__name__
            else:
                raise AssertionError("只读事务未阻止写入")
        finally:
            event.remove(test_engine, "before_cursor_execute", attempt_write)
        assert report() == result
        print("PASS: PostgreSQL 只读事务拒绝写入，报告后原记录数量完全一致")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次保留策略测试 schema")


if __name__ == "__main__":
    main()
