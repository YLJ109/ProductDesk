"""检索问题改写模拟检查，使用真实提示模板，不调用云端。"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from app.modules.rag import answer


class RewriteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        runtime = patch.object(
            answer, "load_runtime_model", return_value=SimpleNamespace(source="environment", provider="bailian")
        )
        runtime.start()
        self.addCleanup(runtime.stop)
        self.settings = SimpleNamespace(
            rag_rewrite_enabled=True,
            rag_rewrite_timeout_seconds=10,
            rag_rewrite_max_tokens=256,
            chat_input_max_chars=2000,
            llm_provider="bailian",
        )
        replacement = patch.object(answer, "settings", self.settings)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.history = [("human", "AIR-01怎么安装？"), ("ai", "先固定底座。")]

    async def test_no_history_or_disabled_does_not_call_model(self):
        with patch.object(answer, "create_bailian_chat") as factory:
            self.assertEqual(await answer.rewrite_question("怎么安装？", []), "怎么安装？")
            self.settings.rag_rewrite_enabled = False
            self.assertEqual(await answer.rewrite_question("下一步？", self.history), "下一步？")
        factory.assert_not_called()

    async def test_history_and_question_reach_model(self):
        received = []

        async def respond(prompt, **kwargs):
            received.extend(prompt.to_messages())
            return AIMessage(content="AIR-01固定底座后的安装步骤是什么？")

        with patch.object(answer, "create_bailian_chat", return_value=RunnableLambda(respond)):
            result = await answer.rewrite_question("下一步呢？", self.history)
        self.assertIn("AIR-01", result)
        self.assertEqual([item.type for item in received], ["system", "human", "ai", "human"])
        self.assertIn("下一步呢？", received[-1].content)

    async def test_bad_output_falls_back(self):
        for text in ("", "字" * 2001):

            async def respond(prompt, **kwargs):
                return AIMessage(content=text)

            with patch.object(answer, "create_bailian_chat", return_value=RunnableLambda(respond)):
                self.assertEqual(await answer.rewrite_question("下一步？", self.history), "下一步？")

    async def test_timeout_falls_back(self):
        async def respond(prompt, **kwargs):
            raise TimeoutError("模拟超时")

        with patch.object(answer, "create_bailian_chat", return_value=RunnableLambda(respond)):
            self.assertEqual(await answer.rewrite_question("下一步？", self.history), "下一步？")


if __name__ == "__main__":
    unittest.main(verbosity=2)
