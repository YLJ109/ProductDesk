"""真实隔离 PostgreSQL 用量保存；模型均为离线夹具。"""

import asyncio
import importlib.util
import os
from contextlib import aclosing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from langchain_core.language_models.fake_chat_models import FakeListChatModel, FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import model_registry  # noqa: F401
from app.db.base import Base
from app.db.session import engine
from app.modules.agent import graph
from app.modules.agent import service as agent_service
from app.modules.auth.models.user import User
from app.modules.conversations import service, streaming
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.conversations.models.model_call import ModelCallRecord
from app.modules.conversations.schemas import MessageCreate
from app.modules.conversations.usage import ModelCallUsage
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.rag import answer
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from tests.unit.legacy.check_agent_stream import RoutedTestModel


def main():
    """测试数据只在本次随机 schema 中，结束后准确清理。"""
    if os.getenv("PLATFORM_TEST_ISOLATED") != "1" or get_settings().db_host != "postgres":
        raise SystemExit("仅允许在 productdesk-p8 隔离容器运行")
    schema = "p8_usage_save_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_engine = engine.execution_options(schema_translate_map={None: schema})
    try:
        Base.metadata.create_all(
            test_engine, tables=[t for t in Base.metadata.sorted_tables if t.name != "model_call_usage"]
        )
        spec = importlib.util.spec_from_file_location(
            "usage_migration", Path("migrations/versions/f374c01d9526_add_model_call_usage.py")
        )
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        with engine.begin() as connection:
            connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()

        def session_factory():
            return Session(test_engine, expire_on_commit=False)

        uid, wid, kid, knowledge_id, agent_id = [uuid4() for _ in range(5)]
        scope = dict(user_id=uid, workspace_id=wid, knowledge_base_id=kid)
        with session_factory() as session, session.begin():
            session.add(User(id=uid, email=f"usage-{uid}@example.com", password_hash="test-only"))
            session.flush()
            session.add(Workspace(id=wid, owner_id=uid, name="用量隔离验收"))
            session.flush()
            session.add_all(
                [
                    Membership(workspace_id=wid, user_id=uid, role="owner"),
                    KnowledgeBase(id=kid, workspace_id=wid, name="用量验收"),
                ]
            )
            session.flush()
            session.add_all(
                [
                    Conversation(
                        id=knowledge_id, created_by=uid, workspace_id=wid, knowledge_base_id=kid, mode="knowledge"
                    ),
                    Conversation(id=agent_id, created_by=uid, workspace_id=wid, knowledge_base_id=kid, mode="agent"),
                ]
            )

        async def collect(request_id, conversation_id, stop=False):
            events = []
            async with aclosing(
                streaming.stream_turn(
                    MessageCreate(request_id=request_id, content="你好"), **scope, conversation_id=conversation_id
                )
            ) as stream:
                async for item in stream:
                    events.append(item)
                    if stop and item.startswith("event: delta"):
                        break
            return events

        def rows(request_id):
            with session_factory() as session:
                message = session.scalar(
                    select(Message).where(Message.request_id == request_id, Message.role == "assistant")
                )
                records = session.scalars(select(ModelCallRecord).where(ModelCallRecord.message_id == message.id)).all()
                return message, records

        with (
            patch.object(streaming, "SessionLocal", session_factory),
            patch.object(streaming.retrieval_service, "prepare_answer_sources", return_value=[]),
            patch.object(streaming.retrieval_service, "format_sources", return_value="离线验收资料"),
        ):
            request_id = uuid4()
            model = FakeMessagesListChatModel(
                responses=[
                    AIMessage(
                        content="验收回答", usage_metadata={"input_tokens": 4, "output_tokens": 2, "total_tokens": 6}
                    )
                ]
            )
            with patch.object(answer, "create_chat_model", return_value=model):
                events = asyncio.run(collect(request_id, knowledge_id))
            assert not any(item.startswith("event: error") for item in events), events
            message, records = rows(request_id)
            assert message.status == "completed" and len(records) == 1
            assert records[0].total_tokens == 6 and records[0].workspace_id == wid
            with patch.object(answer, "create_chat_model") as factory:
                asyncio.run(collect(request_id, knowledge_id))
                factory.assert_not_called()
            assert len(rows(request_id)[1]) == 1
            with session_factory() as session:
                assert not service.finish_turn(
                    session,
                    **scope,
                    conversation_id=knowledge_id,
                    request_id=request_id,
                    content="重复",
                    status="completed",
                    model_usage=[],
                )
            print("PASS: 知识问答真实用量保存、重复请求/重复收尾不重复计数")

            request_id = uuid4()
            model = RoutedTestModel(responses=[AIMessage(content="离线助手回答")])
            with (
                patch.object(graph, "create_chat_model", return_value=model),
                patch.object(agent_service, "create_chat_model", return_value=model),
            ):
                events = asyncio.run(collect(request_id, agent_id))
            assert not any(item.startswith("event: error") for item in events), events
            message, records = rows(request_id)
            assert message.status == "completed" and records
            assert all(row.total_tokens is None for row in records)
            print("PASS: 综合助手回调保存，供应商未返回的用量保持 NULL")

            for stop in (True, False):
                request_id = uuid4()
                model = FakeListChatModel(responses=["离线流式回答"], error_on_chunk_number=None if stop else 0)
                with patch.object(answer, "create_chat_model", return_value=model):
                    asyncio.run(collect(request_id, knowledge_id, stop=stop))
                message, records = rows(request_id)
                expected = "stopped" if stop else "failed"
                assert message.status == expected, message.status
                assert records and any(row.status == expected for row in records)
            print("PASS: 中途停止/模型失败仍保存调用终态与未知用量")

        request_id = uuid4()
        with session_factory() as session:
            turn = service.start_turn(
                session, MessageCreate(request_id=request_id, content="事务回滚"), **scope, conversation_id=knowledge_id
            )
        record = ModelCallUsage(run_id=uuid4(), provider="test", model="offline", status="completed", duration_ms=1)

        def fail_insert(*args):
            raise RuntimeError("injected usage insert failure")

        event.listen(ModelCallRecord, "before_insert", fail_insert)
        try:
            with session_factory() as session:
                try:
                    service.finish_turn(
                        session,
                        **scope,
                        conversation_id=knowledge_id,
                        request_id=request_id,
                        content="不应提交",
                        status="completed",
                        model_usage=[record],
                    )
                except RuntimeError as exc:
                    assert str(exc) == "injected usage insert failure"
                else:
                    raise AssertionError("未触发写入故障")
        finally:
            event.remove(ModelCallRecord, "before_insert", fail_insert)
        message, records = rows(request_id)
        assert message.id == turn.assistant_message.id and message.status == "generating" and not records
        assert message.content == ""
        with session_factory() as session:
            assert session.scalar(select(func.count(ModelCallRecord.id))) >= 4
        print("PASS: 用量写入失败时回答与用量同事务回滚")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次用量验收 schema，未修改真实业务数据")


if __name__ == "__main__":
    main()
