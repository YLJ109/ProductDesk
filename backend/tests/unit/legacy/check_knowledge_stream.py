"""检查流事件、模型异常及关闭；不连接数据库或真实模型。"""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.modules.knowledge.services import retrieval as service
from app.modules.rag import answer
from app.modules.rag.grounding import encode_sources


class StreamTests(unittest.TestCase):
    def setUp(self):
        # 单元测试固定配置来源；不让模型替身之前的配置读取连接真实数据库。
        runtime = patch.object(
            answer,
            "load_runtime_model",
            side_effect=lambda: SimpleNamespace(source="environment", provider=answer.settings.llm_provider),
        )
        runtime.start()
        self.addCleanup(runtime.stop)

    def test_unverified_model_chunks_are_buffered_until_validation(self):
        async def check():
            closed = []

            async def chunks(*args, **kwargs):
                try:
                    yield '{"excerpts":[{"source":1,'
                    yield '"text":"第一段第二段"}]}'
                finally:
                    closed.append(True)

            chain = MagicMock()
            chain.astream.side_effect = chunks
            prompt = MagicMock()
            prompt.__or__.return_value.__or__.return_value = chain
            with (
                patch.object(answer, "ANSWER_PROMPT", prompt),
                patch.object(answer, "create_bailian_chat"),
                patch.object(answer.settings, "llm_provider", "bailian"),
            ):
                stream = answer.stream_answer("问题", encode_sources([{"number": 1, "content": "第一段第二段"}]))
                self.assertIn("> 第一段第二段 [1]", await anext(stream))
                self.assertEqual(closed, [True])
                await stream.aclose()
                self.assertEqual(closed, [True])

        asyncio.run(check())

    def test_empty_context_skips_model(self):
        async def collect():
            return [text async for text in answer.stream_answer("问题", " ")]

        with patch.object(answer, "create_bailian_chat") as factory:
            self.assertTrue(asyncio.run(collect()))
        factory.assert_not_called()


if __name__ == "__main__":
    if not hasattr(answer, "stream_answer") or not hasattr(service, "prepare_answer_sources"):
        raise SystemExit("请先保存本轮模型流、共享来源函数和流式路由，再运行脚本。")
    unittest.main(verbosity=2)
