"""用官方模型回调链验证知识问答用量，不调用外部模型。"""

import inspect
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from app.modules.conversations.usage import ModelUsageRecorder
from app.modules.rag import answer


class RagUsageTests(unittest.IsolatedAsyncioTestCase):
    """模型响应为夹具，提示模板、解析器、异步回调链为真实实现。"""

    def setUp(self):
        self.recorder = ModelUsageRecorder("test", "offline")
        self.model = FakeMessagesListChatModel(
            responses=[
                AIMessage(
                    content="中文验收回答", usage_metadata={"input_tokens": 4, "output_tokens": 2, "total_tokens": 6}
                )
            ]
        )

    async def test_answer_callback(self):
        with patch.object(answer, "create_chat_model", return_value=self.model):
            text = "".join([chunk async for chunk in answer.stream_answer("问题", "资料", callbacks=[self.recorder])])
        self.assertEqual(text, "中文验收回答")
        records = self.recorder.finish()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].total_tokens, 6)
        self.assertEqual(records[0].status, "completed")

    async def test_rewrite_callback(self):
        settings = SimpleNamespace(rag_rewrite_enabled=True, rag_rewrite_timeout_seconds=5, rag_rewrite_max_tokens=100)
        with (
            patch.object(answer, "settings", settings),
            patch.object(answer, "create_chat_model", return_value=self.model),
        ):
            result = await answer.rewrite_question("下一步", [("human", "如何安装")], callbacks=[self.recorder])
        self.assertEqual(result, "中文验收回答")
        self.assertEqual(self.recorder.finish()[0].input_tokens, 4)

    async def test_skipped_calls_are_not_counted(self):
        settings = SimpleNamespace(rag_rewrite_enabled=True)
        with patch.object(answer, "settings", settings), patch.object(answer, "create_chat_model") as factory:
            await answer.rewrite_question("问题", [], callbacks=[self.recorder])
            chunks = [chunk async for chunk in answer.stream_answer("问题", "", callbacks=[self.recorder])]
        factory.assert_not_called()
        self.assertEqual(chunks, [answer.EMPTY_ANSWER])
        self.assertEqual(self.recorder.finish(), [])

    async def test_old_callers_still_work(self):
        with patch.object(answer, "create_chat_model", return_value=self.model):
            self.assertEqual("".join([chunk async for chunk in answer.stream_answer("问题", "资料")]), "中文验收回答")


if __name__ == "__main__":
    if "callbacks" not in inspect.signature(answer.stream_answer).parameters:
        raise SystemExit("待保存：answer.py 尚未接入 callbacks 参数，未执行回调链验收。")
    unittest.main()
