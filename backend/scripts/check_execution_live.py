"""实际计时与隔离 PostgreSQL 消息往返；供应商模型替换为离线模型。"""

import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from app.modules.agent import service as agent_service
from app.modules.conversations.execution import ExecutionRecorder
from tests.unit.legacy.check_agent_stream import AgentStreamTests


class RecorderTests(unittest.TestCase):
    def test_cancelled_and_late_callbacks(self):
        recorder = ExecutionRecorder()
        key = uuid4()
        recorder.on_chat_model_start({}, [], run_id=key, metadata={"langgraph_node": "router"})
        result = recorder.finish("stopped")
        recorder.on_llm_end(None, run_id=key)
        self.assertEqual(result.steps[0].kind, "routing")
        self.assertEqual(result.steps[0].status, "stopped")
        self.assertEqual(recorder.snapshot(), result)

    def test_parallel_completion_keeps_start_order(self):
        recorder = ExecutionRecorder()
        recorder.start("a", "model")
        recorder.start("b", "tool")
        recorder.end("b")
        self.assertEqual(recorder.snapshot().steps, [])
        recorder.end("a", "failed")
        self.assertEqual([step.kind for step in recorder.finish("failed").steps], ["model", "tool"])

    def test_step_failure_is_not_success(self):
        recorder = ExecutionRecorder()
        with self.assertRaises(ValueError), recorder.step("validation"):
            raise ValueError("test")
        self.assertEqual(recorder.finish("failed").steps[0].status, "failed")


class CallbackTests(AgentStreamTests):
    async def test_model_and_tool_callbacks(self):
        @tool
        def lookup() -> str:
            """返回离线测试产品。"""
            return "product"

        self.model(
            [
                AIMessage(content="", tool_calls=[{"name": "lookup", "args": {}, "id": "t1"}]),
                AIMessage(content="查询完成"),
            ],
            intent="product",
        )
        recorder = ExecutionRecorder()
        with patch.object(agent_service, "create_product_tools", return_value=[lookup]):
            events = [
                event
                async for event in agent_service.stream_agent("查询产品", **self.scope, execution_callback=recorder)
            ]
        self.assertTrue(events)
        trace = recorder.finish("completed")
        self.assertEqual([step.kind for step in trace.steps], ["model", "tool", "model"])
        self.assertTrue(all(step.status == "completed" for step in trace.steps))


def check_database():
    """所有夹具处于外层回滚事务，不接触用户现有消息。"""
    from sqlalchemy.orm import Session

    from app.db import model_registry  # noqa: F401
    from app.db.session import engine
    from app.modules.agent import graph
    from app.modules.auth.models.user import User
    from app.modules.conversations import service, streaming
    from app.modules.conversations.models.conversation import Conversation
    from app.modules.conversations.schemas import MessageCreate
    from app.modules.knowledge.models.knowledge_base import KnowledgeBase
    from app.modules.workspaces.models.membership import Membership
    from app.modules.workspaces.models.workspace import Workspace
    from tests.unit.legacy.check_agent_stream import RoutedTestModel

    uid, wid, kid, cid, request_id = (uuid4() for _ in range(5))
    scope = dict(user_id=uid, workspace_id=wid, knowledge_base_id=kid, conversation_id=cid)
    with engine.connect() as connection:
        transaction = connection.begin()
        try:

            def session_factory():
                return Session(bind=connection, join_transaction_mode="create_savepoint")

            with session_factory() as session, session.begin():
                session.add(User(id=uid, email=f"trace-{uid.hex}@example.com", password_hash="disabled-test-user"))
                session.flush()
                session.add(Workspace(id=wid, owner_id=uid, name="执行记录隔离验收"))
                session.flush()
                session.add(Membership(workspace_id=wid, user_id=uid, role="owner"))
                session.add(KnowledgeBase(id=kid, workspace_id=wid, name="测试资料", visibility="workspace"))
                session.flush()
                session.add(Conversation(id=cid, workspace_id=wid, knowledge_base_id=kid, created_by=uid, mode="agent"))

            async def collect():
                return [
                    event
                    async for event in streaming.stream_turn(
                        MessageCreate(request_id=request_id, content="你好"), **scope
                    )
                ]

            model = RoutedTestModel(responses=[AIMessage(content="你好，这是测试回答")])
            with (
                patch.object(streaming, "SessionLocal", session_factory),
                patch.object(graph, "create_chat_model", return_value=model),
                patch.object(agent_service, "create_chat_model", return_value=model),
            ):
                events = asyncio.run(collect())
            assert not any(event.startswith("event: error\n") for event in events), events
            final_trace = json.loads(
                [event for event in events if event.startswith("event: execution\n")][-1].split("data: ", 1)[1]
            )
            with session_factory() as session:
                history = service.list_messages(session, **scope)
            assert history.items[-1].execution_trace.model_dump(mode="json") == final_trace
            assert [step["kind"] for step in final_trace["steps"]] == ["model", "validation"]
            assert history.items[0].execution_trace.steps == []
            with session_factory() as session:
                assert not service.finish_turn(
                    session, **scope, request_id=request_id, content="overwrite", status="failed"
                )
            with session_factory() as session:
                assert (
                    service.list_messages(session, **scope).items[-1].execution_trace.model_dump(mode="json")
                    == final_trace
                )
            stopped_request = uuid4()

            async def stop_early():
                from contextlib import aclosing

                async with aclosing(
                    streaming.stream_turn(MessageCreate(request_id=stopped_request, content="中途停止"), **scope)
                ) as events:
                    async for event in events:
                        if event.startswith("event: delta\n"):
                            break

            model = RoutedTestModel(responses=[AIMessage(content="这段回答将在第一片段后中止")])
            with (
                patch.object(streaming, "SessionLocal", session_factory),
                patch.object(graph, "create_chat_model", return_value=model),
                patch.object(agent_service, "create_chat_model", return_value=model),
            ):
                asyncio.run(stop_early())
            with session_factory() as session:
                stopped = service.list_messages(session, **scope).items[-1]
            assert stopped.status == "stopped"
            assert stopped.execution_trace.steps
            assert any(step.status == "stopped" for step in stopped.execution_trace.steps)
            with session_factory() as session, session.begin():
                session.get(Conversation, cid).mode = "knowledge"

            async def answer(*args, **kwargs):
                yield "知识回答"

            knowledge_request = uuid4()

            async def collect_knowledge():
                return [
                    event
                    async for event in streaming.stream_turn(
                        MessageCreate(request_id=knowledge_request, content="查询资料"), **scope
                    )
                ]

            with (
                patch.object(streaming, "SessionLocal", session_factory),
                patch.object(streaming, "rewrite_question", AsyncMock(return_value="查询资料")),
                patch.object(streaming, "stream_answer", answer),
                patch.object(streaming.retrieval_service, "prepare_answer_sources", return_value=[]),
            ):
                knowledge_events = asyncio.run(collect_knowledge())
            assert not any(event.startswith("event: error\n") for event in knowledge_events)
            with session_factory() as session:
                knowledge_reply = service.list_messages(session, **scope).items[-1]
            assert knowledge_reply.status == "completed"
            assert [step.kind for step in knowledge_reply.execution_trace.steps] == [
                "rewrite",
                "retrieval",
                "model",
                "validation",
            ]
            print("PASS: PostgreSQL + 两种模式流式记录 + 历史读取 + 重复收尾保护 + 中途停止保存")
        finally:
            transaction.rollback()
            print("CLEANUP: 本次测试外层事务已回滚")


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RecorderTests)
    suite.addTest(CallbackTests("test_model_and_tool_callbacks"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    check_database()
