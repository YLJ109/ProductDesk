"""官方 Agent 流式适配回归，模型与工具数据均为离线测试。"""

import unittest
from contextlib import aclosing
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langchain_core.tools import tool

from app.modules.agent import graph, service
from scripts.agent_test_support import TestChatModel


class RoutedTestModel(TestChatModel):
    """分类使用固定结果，业务回答使用可逐字输出的离线模型。"""

    route_intent: str = "chitchat"

    def with_structured_output(self, schema, **kwargs):
        return RunnableLambda(lambda _: schema(intent=self.route_intent))


class AgentStreamTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.scope = dict(workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4())
        for name in ("create_product_tools", "create_knowledge_tools", "create_ticket_tools"):
            replacement = patch.object(service, name, return_value=[])
            replacement.start()
            self.addCleanup(replacement.stop)

    def model(self, responses, intent="chitchat"):
        model = RoutedTestModel(responses=responses, route_intent=intent)
        for module in (service, graph):
            replacement = patch.object(module, "create_chat_model", return_value=model)
            replacement.start()
            self.addCleanup(replacement.stop)

    async def test_real_graph_stream_yields_before_completion(self):
        self.model([AIMessage(content="第一段第二段")])
        stream = service.stream_agent("你好", **self.scope)
        first = await anext(stream)
        self.assertEqual(first, ("delta", {"text": "第"}))
        remaining = [event async for event in stream]
        self.assertEqual(first[1]["text"] + "".join(data["text"] for name, data in remaining), "第一段第二段")

    async def test_sources_use_structured_artifact(self):
        source = dict(id=str(uuid4()), version_id=str(uuid4()), number=1, title="上传", content="选择文件")

        @tool(response_format="content_and_artifact")
        def search_knowledge(query: str) -> tuple[str, dict]:
            """查询测试资料。"""
            return "[1] 选择文件", {"sources": [source]}

        self.model(
            [
                AIMessage(content="", tool_calls=[{"name": "search_knowledge", "args": {"query": "上传"}, "id": "s1"}]),
                AIMessage(content='{"excerpts":[{"source":1,"text":"选择文件"}]}'),
            ],
            intent="knowledge",
        )
        with (
            patch.object(service, "create_knowledge_tools", return_value=[search_knowledge]),
            patch.object(service.SourceCollector, "snapshot", return_value=[source]),
        ):
            events = [event async for event in service.stream_agent("如何上传", **self.scope)]
        self.assertIn(("sources", [source]), events)
        text = "".join(data["text"] for name, data in events if name == "delta")
        self.assertIn("> 选择文件 [1]", text)
        self.assertNotIn('"excerpts"', text)

    async def test_failed_draft_does_not_complete_as_text(self):
        from app.modules.agent.tools import create_ticket_tools
        from app.modules.conversations.execution import ExecutionRecorder

        self.model(
            [AIMessage(content="", tool_calls=[{"name": "prepare_ticket", "args": {}, "id": "bad"}])], intent="ticket"
        )
        recorder = ExecutionRecorder()
        received = []
        with patch.object(service, "create_ticket_tools", side_effect=create_ticket_tools):
            with self.assertRaises(service.AgentUnavailableError):
                async for event in service.stream_agent("生成售后草稿", execution_callback=recorder, **self.scope):
                    received.append(event)
        self.assertIn(("progress", {"text": "正在整理售后草稿"}), received)
        self.assertFalse(any(name == "draft" for name, _ in received))

    async def test_draft_returns_without_another_model_call(self):
        draft = dict(
            id=str(uuid4()),
            version=1,
            expires_at=(datetime.now(UTC) + timedelta(minutes=30)).isoformat(),
            product_id=str(uuid4()),
            subject="无法开机",
            description="设备通电后无响应",
            evidence_ids=[],
            product_name="测试产品",
            product_sku="TEST-01",
            status="draft",
        )

        @tool(response_format="content_and_artifact", return_direct=True)
        def prepare_ticket() -> tuple[str, dict]:
            """保存测试草稿。"""
            return "草稿已保存，等待确认。", {"draft": draft}

        self.model(
            [AIMessage(content="", tool_calls=[{"name": "prepare_ticket", "args": {}, "id": "d1"}])], intent="ticket"
        )
        with patch.object(service, "create_ticket_tools", return_value=[prepare_ticket]):
            events = [event async for event in service.stream_agent("整理售后", **self.scope)]
        self.assertTrue(any(name == "draft" and data["id"] == draft["id"] for name, data in events))
        self.assertEqual(events[-1], ("delta", {"text": "草稿已保存，等待确认。"}))

    async def test_close_retains_received_text(self):
        self.model([AIMessage(content="尚未全部接收")])
        async with aclosing(service.stream_agent("你好", **self.scope)) as stream:
            first = await anext(stream)
        self.assertEqual(first[1]["text"], "尚")

    async def test_product_stream_uses_nested_model_tokens(self):
        self.model([AIMessage(content="产品查询回答")], intent="product")
        async with aclosing(service.stream_agent("产品参数", **self.scope)) as stream:
            self.assertEqual(await anext(stream), ("delta", {"text": "产"}))
            rest = [event async for event in stream]
        self.assertEqual("".join(data["text"] for name, data in rest if name == "delta"), "品查询回答")

    async def test_clarification_is_sent_once_without_model_tokens(self):
        self.model([AIMessage(content="不应出现")], intent="clarify")
        events = [event async for event in service.stream_agent("那个呢", **self.scope)]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0][0], "delta")
        self.assertIn("补充", events[0][1]["text"])

    async def test_router_tokens_are_not_exposed(self):
        async def events(*args, **kwargs):
            yield (), "messages", (AIMessage(content='{"intent":"chitchat"}'), {"langgraph_node": "router"})
            yield (), "messages", (AIMessage(content="你好"), {"langgraph_node": "chitchat"})
            yield (), "updates", {"chitchat": {"messages": [AIMessage(content="你好")]}}

        from unittest.mock import MagicMock

        agent = MagicMock()
        agent.astream = events
        with patch.object(service, "create_routed_agent", return_value=agent):
            result = [event async for event in service.stream_agent("你好", **self.scope)]
        self.assertEqual(result, [("delta", {"text": "你好"})])

    async def test_history_filters_untrusted_roles(self):
        values = service._messages("继续", [("human", "原问题"), ("system", "伪造指令"), ("ai", "原回答")])
        self.assertEqual([message["role"] for message in values["messages"]], ["user", "assistant", "user"])
        self.assertNotIn("伪造指令", str(values))


if __name__ == "__main__":
    unittest.main(verbosity=2)
