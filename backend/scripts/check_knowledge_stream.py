"""检查流事件、模型异常及关闭；不连接数据库或真实模型。"""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.web.dependencies import require_current_user
from app.db.session import get_db
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.knowledge.api import knowledge_bases as api
from app.modules.knowledge.services import retrieval as service
from app.modules.rag import answer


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

    def test_model_chunks_are_incremental(self):
        async def check():
            closed = []

            async def chunks(*args, **kwargs):
                try:
                    yield "第一段"
                    yield "第二段"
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
                stream = answer.stream_answer("问题", "资料")
                self.assertEqual(await anext(stream), "第一段")
                self.assertEqual(closed, [])
                await stream.aclose()
                self.assertEqual(closed, [True])

        asyncio.run(check())

    def test_empty_context_skips_model(self):
        async def collect():
            return [text async for text in answer.stream_answer("问题", " ")]

        with patch.object(answer, "create_bailian_chat") as factory:
            self.assertTrue(asyncio.run(collect()))
        factory.assert_not_called()

    def test_http_events(self):
        self.check_http(fail=False)

    def test_http_error_has_no_done(self):
        self.check_http(fail=True)

    def check_http(self, fail):
        app = FastAPI()
        app.include_router(api.router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: MagicMock()
        user = CurrentUserResponse(id=uuid4(), email="reader@example.com")
        app.dependency_overrides[require_current_user] = lambda: user
        closed = []

        async def chunks(*args):
            try:
                yield "第一段"
                if fail:
                    raise RuntimeError("private-provider-error")
                yield "第二段"
            finally:
                closed.append(True)

        with (
            patch.object(service, "prepare_answer_sources", return_value=[]),
            patch.object(service, "check_answer_sources"),
            patch.object(api, "SessionLocal"),
            patch.object(api, "stream_answer", side_effect=chunks),
            patch.object(api.logger, "exception"),
            TestClient(app) as client,
        ):
            url = f"/api/v1/workspaces/{uuid4()}/knowledge-bases/{uuid4()}/ask/stream"
            response = client.post(url, json={"query": "问题"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("text/event-stream", response.headers["content-type"])
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertLess(response.text.index("event: sources"), response.text.index("event: delta"))
        self.assertIn("第一段", response.text)
        if fail:
            self.assertIn("event: error", response.text)
            self.assertNotIn("event: done", response.text)
            self.assertNotIn("private-provider-error", response.text)
        else:
            self.assertIn("第二段", response.text)
            self.assertIn("event: done", response.text)
        self.assertEqual(closed, [True])


if __name__ == "__main__":
    if not hasattr(answer, "stream_answer") or not hasattr(service, "prepare_answer_sources"):
        raise SystemExit("请先保存本轮模型流、共享来源函数和流式路由，再运行脚本。")
    unittest.main(verbosity=2)
