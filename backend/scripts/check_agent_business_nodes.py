"""主图执行真实 LangGraph；模型、工具工厂和子 Agent 使用模拟。"""

import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage

from app.modules.agent import graph, service
from app.modules.agent.schemas import AgentRoute


class BusinessNodeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.scope = dict(workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4())
        self.model = MagicMock()
        self.route = self.model.with_structured_output.return_value
        self.route.ainvoke = AsyncMock(return_value=AgentRoute(intent="chitchat"))
        self.model.ainvoke = AsyncMock(return_value=AIMessage(content="你好"))
        self.mock(graph, "create_chat_model", self.model)
        self.mock(service, "create_chat_model", self.model)
        self.product = self.mock(service, "create_product_tools", ["product-tool"])
        self.knowledge = self.mock(service, "create_knowledge_tools", ["knowledge-tool"])
        self.ticket = self.mock(service, "create_ticket_tools", ["ticket-tool"])
        self.agent = MagicMock()

        async def answer(values):
            return {"messages": [*values["messages"], AIMessage(content="模拟业务回答")]}

        self.agent.ainvoke = AsyncMock(side_effect=answer)
        self.factory = self.mock(service, "create_agent", self.agent)

    def mock(self, obj, name, value):
        replacement = patch.object(obj, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    async def ask(self, intent):
        self.route.ainvoke.return_value = AgentRoute(intent=intent)
        agent = service.create_routed_agent(**self.scope)
        return await agent.ainvoke({"messages": [HumanMessage(content="测试问题")]})

    async def test_chitchat_creates_no_business_tools(self):
        await self.ask("chitchat")
        self.product.assert_not_called()
        self.knowledge.assert_not_called()
        self.ticket.assert_not_called()
        self.factory.assert_not_called()

    async def test_product_has_only_product_tools(self):
        result = await self.ask("product")
        self.assertEqual(self.factory.call_args.kwargs["tools"], ["product-tool"])
        self.product.assert_called_once_with(workspace_id=self.scope["workspace_id"], user_id=self.scope["user_id"])
        self.knowledge.assert_not_called()
        self.ticket.assert_not_called()
        self.assertEqual(len(result["messages"]), 2)

    async def test_knowledge_scope_and_sources_are_isolated(self):
        await self.ask("knowledge")
        first = self.knowledge.call_args.kwargs["sources"]
        await self.ask("knowledge")
        self.assertIsNot(first, self.knowledge.call_args.kwargs["sources"])
        self.assertEqual(self.factory.call_args.kwargs["tools"], ["knowledge-tool"])
        for key, value in self.scope.items():
            self.assertEqual(self.knowledge.call_args.kwargs[key], value)
        self.ticket.assert_not_called()

    async def test_ticket_has_all_required_tools_and_limits(self):
        await self.ask("ticket")
        options = self.factory.call_args.kwargs
        self.assertEqual(options["tools"], ["product-tool", "knowledge-tool", "ticket-tool"])
        self.ticket.assert_called_once_with(**self.scope)
        self.assertEqual(len(options["middleware"]), 3)
        self.assertIn("不能直接创建正式售后单", options["system_prompt"])

    async def test_clarify_has_no_business_tools(self):
        await self.ask("clarify")
        self.factory.assert_not_called()
        self.product.assert_not_called()
        self.knowledge.assert_not_called()
        self.ticket.assert_not_called()


def main():
    if not hasattr(service, "create_routed_agent"):
        raise SystemExit("请先修正 graph.py 的路由提示词，在 service.py 保存导入和 create_routed_agent。")
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(BusinessNodeTests)
    )
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("通过：5 项业务节点组装检查；未调用真实模型、数据库、RAG 或售后保存。")


if __name__ == "__main__":
    main()
