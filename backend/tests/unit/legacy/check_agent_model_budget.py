"""统一路由与业务模型预算离线检查；--preview 仅内存加载待手写修改。"""

import argparse
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from app.modules.agent import graph, service
from app.modules.agent.exceptions import AgentLimitError
from tests.unit.legacy.check_agent_stream import RoutedTestModel


class BudgetTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.scope = dict(workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4())

    async def collect(self, limit, intent, responses, tools=None):
        settings = service.get_settings().model_copy(update={"agent_model_call_limit": limit})
        model = RoutedTestModel(responses=responses, route_intent=intent)
        with (
            patch.object(service, "get_settings", return_value=settings),
            patch.object(graph, "get_settings", return_value=settings),
            patch.object(service, "create_chat_model", return_value=model),
            patch.object(graph, "create_chat_model", return_value=model),
            patch.object(service, "create_product_tools", return_value=tools or []),
            patch.object(service, "create_knowledge_tools", return_value=[]),
            patch.object(service, "create_ticket_tools", return_value=[]),
        ):
            return [event async for event in service.stream_agent("测试问题", **self.scope)]

    async def test_one_call_allows_fixed_clarification(self):
        events = await self.collect(1, "clarify", [AIMessage(content="不应调用")])
        self.assertTrue(any(name == "delta" for name, _ in events))

    async def test_one_call_blocks_chat_answer(self):
        with self.assertRaises(AgentLimitError):
            await self.collect(1, "chitchat", [AIMessage(content="不应输出")])

    async def test_one_call_blocks_business_answer(self):
        with self.assertRaises(AgentLimitError):
            await self.collect(1, "product", [AIMessage(content="不应输出")])

    async def test_two_calls_allow_chat(self):
        events = await self.collect(2, "chitchat", [AIMessage(content="你好")])
        self.assertEqual("".join(data["text"] for name, data in events if name == "delta"), "你好")

    async def tool_round(self, limit):
        @tool
        def lookup() -> str:
            """返回离线产品事实。"""
            return "测试产品"

        return await self.collect(
            limit,
            "product",
            [
                AIMessage(content="", tool_calls=[{"name": "lookup", "args": {}, "id": "call1"}]),
                AIMessage(content="找到产品"),
            ],
            [lookup],
        )

    async def test_two_calls_block_second_business_call(self):
        with self.assertRaises(AgentLimitError):
            await self.tool_round(2)

    async def test_three_calls_allow_tool_round(self):
        events = await self.tool_round(3)
        self.assertEqual("".join(data["text"] for name, data in events if name == "delta"), "找到产品")

    async def test_independent_requests_do_not_share_budget(self):
        for _ in range(2):
            await self.tool_round(3)


def preview():
    """拟交付改动只作用于本进程，不写业务源码。"""
    source = Path(graph.__file__).read_text(encoding="utf-8")
    source = source.replace(
        "from app.modules.agent.exceptions import AgentRunConflictError",
        "from app.core.config import get_settings\nfrom app.modules.agent.exceptions import AgentLimitError, AgentRunConflictError",
    )
    source = source.replace(
        "    model = create_chat_model()",
        "    model_call_limit = get_settings().agent_model_call_limit\n    model = create_chat_model()",
        1,
    )
    source = source.replace(
        "    async def chichat_node(state: AgentGraphState) -> dict:\n",
        '    async def chichat_node(state: AgentGraphState) -> dict:\n        if model_call_limit < 2:\n            raise AgentLimitError("模型调用已达上限，请缩小问题范围")\n',
        1,
    )
    exec(compile(source, graph.__file__, "exec"), graph.__dict__)
    source = Path(service.__file__).read_text(encoding="utf-8")
    start = source.index("def create_routed_agent(")
    before, after = source[:start], source[start:]
    after = after.replace(
        "        agent = create_agent(",
        '        remaining_model_calls = settings.agent_model_call_limit - 1\n        if remaining_model_calls < 1:\n            raise AgentLimitError("模型调用已达上限，请缩小问题范围")\n        agent = create_agent(',
        1,
    )
    after = after.replace(
        "ModelCallLimitMiddleware(run_limit=settings.agent_model_call_limit,",
        "ModelCallLimitMiddleware(run_limit=remaining_model_calls,",
        1,
    )
    exec(compile(before + after, service.__file__, "exec"), service.__dict__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.preview:
        preview()
        print("内存预演，不代表用户已保存统一模型预算。", flush=True)
    elif not hasattr(graph, "get_settings"):
        raise SystemExit("请先保存 graph.py 与 service.py 的统一预算修改；--preview 仅内存预演。")
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BudgetTests))
    if not result.wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
