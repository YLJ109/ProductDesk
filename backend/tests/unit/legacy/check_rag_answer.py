"""检查回答生成；使用模拟模型，不连接云端。"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from pydantic import SecretStr

from app.modules.rag import answer
from app.modules.rag.grounding import encode_sources


class AnswerTests(unittest.TestCase):
    def setUp(self):
        # 单元测试固定配置来源；不让模型替身之前的配置读取连接真实数据库。
        runtime = patch.object(
            answer,
            "load_runtime_model",
            side_effect=lambda: SimpleNamespace(source="environment", provider=answer.settings.llm_provider),
        )
        runtime.start()
        self.addCleanup(runtime.stop)

    def test_bailian_model_config(self):
        with (
            patch.object(answer.settings, "llm_api_base", "https://example.invalid/v1"),
            patch.object(answer.settings, "llm_api_key", SecretStr("test-key")),
            patch.object(answer.settings, "llm_model", "test-chat-model"),
            patch.object(answer, "ChatOpenAI") as client,
        ):
            answer.create_bailian_chat()
        self.assertEqual(client.call_args.kwargs.get("model"), "test-chat-model")

    def test_ollama_does_not_require_bailian(self):
        with (
            patch.object(answer.settings, "llm_api_base", None),
            patch.object(answer.settings, "llm_api_key", SecretStr("")),
            patch.object(answer.settings, "ollama_model", "test-local-model"),
            patch.object(answer, "ChatOpenAI") as client,
        ):
            answer.create_ollama_chat()
        self.assertEqual(client.call_args.kwargs.get("model"), "test-local-model")
        self.assertEqual(client.call_args.kwargs["base_url"], str(answer.settings.ollama_api_base))

    def test_empty_ollama_model(self):
        with (
            patch.object(answer.settings, "llm_api_base", "https://example.invalid/v1"),
            patch.object(answer.settings, "llm_api_key", SecretStr("test-key")),
            patch.object(answer.settings, "ollama_model", "   "),
            patch.object(answer, "ChatOpenAI") as client,
        ):
            with self.assertRaises(ValueError):
                answer.create_ollama_chat()
        client.assert_not_called()

    def test_context_and_question(self):
        messages = []

        def respond(prompt):
            messages.extend(prompt.to_messages())
            return AIMessage(content='{"excerpts":[{"source":1,"text":"点击上传按钮。"}]}')

        with patch.object(answer, "create_bailian_chat", return_value=RunnableLambda(respond)):
            with patch.object(answer.settings, "llm_provider", "bailian"):
                result = answer.generate_answer(
                    "怎样上传？", encode_sources([{"number": 1, "title": "上传", "content": "点击上传按钮。"}])
                )
        self.assertIn("> 点击上传按钮。 [1]", result)
        self.assertEqual(messages[0].type, "system")
        self.assertIn("怎样上传？", messages[-1].content)
        self.assertIn("上传", messages[-1].content)

    def test_empty_context_skips_model(self):
        with patch.object(answer, "create_bailian_chat") as bailian:
            with patch.object(answer, "create_ollama_chat") as ollama:
                result = answer.generate_answer("怎样上传？", "   ")
        self.assertTrue(result)
        bailian.assert_not_called()
        ollama.assert_not_called()

    def test_ollama_selection(self):
        model = RunnableLambda(lambda prompt: AIMessage(content='{"excerpts":[{"source":1,"text":"资料"}]}'))
        with patch.object(answer, "create_ollama_chat", return_value=model) as factory:
            with patch.object(answer.settings, "llm_provider", "ollama"):
                self.assertIn(
                    "> 资料 [1]", answer.generate_answer("问题", encode_sources([{"number": 1, "content": "资料"}]))
                )
        factory.assert_called_once()

    def test_model_failure_is_not_an_answer(self):
        with patch.object(answer, "create_bailian_chat", side_effect=RuntimeError("模型不可用")):
            with patch.object(answer.settings, "llm_provider", "bailian"):
                with self.assertRaisesRegex(RuntimeError, "模型不可用"):
                    answer.generate_answer("问题", "资料")


if __name__ == "__main__":
    unittest.main(verbosity=2)
