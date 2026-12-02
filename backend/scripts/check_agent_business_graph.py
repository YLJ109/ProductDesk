"""执行真实 LangGraph 主图，模型和业务节点使用模拟对象。"""

import unittest
from importlib import import_module
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage
from pydantic import ValidationError


class BusinessGraphTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.module = import_module("app.modules.agent.graph")
        self.schemas = import_module("app.modules.agent.schemas")
        self.model = MagicMock()
        self.model.ainvoke = AsyncMock(return_value=AIMessage(content="你好，有什么可以帮你？"))
        self.router = self.model.with_structured_output.return_value
        self.router.ainvoke = AsyncMock(return_value=self.schemas.AgentRoute(intent="chitchat"))
        replacement = patch.object(self.module, "create_chat_model", return_value=self.model)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.calls = []

        def make_node(name):
            async def node(state):
                self.calls.append(name)
                return {"messages": [AIMessage(content=f"测试节点：{name}")]}

            return node

        self.nodes = {name: make_node(name) for name in ("product", "knowledge", "ticket")}

    async def test_chitchat_calls_no_business_node(self):
        graph = self.module.create_business_graph(self.nodes)
        result = await graph.ainvoke({"messages": [HumanMessage(content="你好")]})
        self.assertEqual(result["intent"], "chitchat")
        self.assertEqual(len(result["messages"]), 2)
        self.assertEqual(self.calls, [])
        self.model.ainvoke.assert_awaited_once()

    async def test_each_business_route_runs_only_selected_node(self):
        for name in self.nodes:
            with self.subTest(intent=name):
                self.calls.clear()
                self.router.ainvoke.return_value = self.schemas.AgentRoute(intent=name)
                result = await self.module.create_business_graph(self.nodes).ainvoke(
                    {"messages": [("user", "测试问题")]}
                )
                self.assertEqual(self.calls, [name])
                self.assertEqual(result["intent"], name)
        self.model.ainvoke.assert_not_awaited()

    async def test_clarification_calls_no_business_or_chat_model(self):
        self.router.ainvoke.return_value = self.schemas.AgentRoute(intent="clarify")
        result = await self.module.create_business_graph(self.nodes).ainvoke({"messages": [("user", "那个呢")]})
        self.assertIn("补充", result["messages"][-1].text)
        self.assertEqual(self.calls, [])
        self.model.ainvoke.assert_not_awaited()

    async def test_router_receives_history_once(self):
        messages = [
            HumanMessage(content="查询设备A"),
            AIMessage(content="请问哪个参数？"),
            HumanMessage(content="重量"),
        ]
        result = await self.module.create_business_graph(self.nodes).ainvoke({"messages": messages})
        sent = self.router.ainvoke.call_args.args[0]
        self.assertEqual(sent[0].content, self.module.ROUTER_PROMPT)
        self.assertEqual([message.content for message in sent[1:]], [message.content for message in messages])
        self.assertEqual(len(result["messages"]), 4)

    async def test_missing_handler_is_rejected(self):
        with self.assertRaises(ValueError):
            self.module.create_business_graph({"product": self.nodes["product"]})

    async def test_invalid_route_is_rejected(self):
        with self.assertRaises(ValidationError):
            self.schemas.AgentRoute(intent="delete_database")

    async def test_router_error_does_not_silently_become_chitchat(self):
        self.router.ainvoke.side_effect = RuntimeError("模拟分类服务失败")
        with self.assertRaises(RuntimeError):
            await self.module.create_business_graph(self.nodes).ainvoke({"messages": [("user", "你好")]})
        self.assertEqual(self.calls, [])
        self.model.ainvoke.assert_not_awaited()


def main():
    from importlib.util import find_spec

    if find_spec("app.modules.agent.graph") is None:
        raise SystemExit("请先保存 graph.py，并在 schemas.py 追加 AgentIntent、AgentRoute。")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(BusinessGraphTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("通过：7 项真实图执行检查；模型和业务节点为模拟，未验证模型分类准确率或页面流式输出。")


if __name__ == "__main__":
    main()
