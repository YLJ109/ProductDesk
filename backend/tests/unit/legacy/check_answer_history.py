"""使用真实 LangChain 提示模板和模拟模型，验证历史进入模型输入。"""

import unittest
from unittest.mock import patch

from langchain_core.messages import AIMessageChunk
from langchain_core.runnables import RunnableLambda

from app.modules.rag import answer
from app.modules.rag.grounding import encode_sources


class AnswerHistoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from app.modules.platform.model_config import environment_runtime

        patcher = patch.object(answer, "load_runtime_model", return_value=environment_runtime())
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_history_order_and_current_sources(self):
        received = []

        async def model(prompt):
            received.extend(prompt.to_messages())
            yield AIMessageChunk(content='{"excerpts":[{"source":1,"text":"当前有效资料"}]}')

        fake = RunnableLambda(model)
        with (
            patch.object(answer, "create_bailian_chat", return_value=fake),
            patch.object(answer, "create_ollama_chat", return_value=fake),
        ):
            result = [
                text
                async for text in answer.stream_answer(
                    "下一步呢？",
                    encode_sources([{"number": 1, "content": "当前有效资料"}]),
                    history=[("human", "如何上传？"), ("ai", "选择文件。")],
                )
            ]
        self.assertIn("当前有效资料", "".join(result))
        self.assertEqual([message.type for message in received], ["system", "human", "ai", "human"])
        self.assertEqual(received[1].content, "如何上传？")
        self.assertIn("当前有效资料", received[-1].content)
        self.assertIn("下一步呢？", received[-1].content)

    async def test_empty_sources_do_not_reuse_old_answer(self):
        with patch.object(answer, "create_bailian_chat") as factory:
            result = [text async for text in answer.stream_answer("继续", "", history=[("ai", "旧答案")])]
        self.assertIn("没有找到", "".join(result))
        factory.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
