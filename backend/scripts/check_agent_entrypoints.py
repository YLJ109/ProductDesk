"""普通入口复用流式执行器的模拟检查，不调用模型。"""

import unittest
from unittest.mock import patch
from uuid import uuid4

from app.modules.agent import service
from app.modules.agent.exceptions import AgentUnavailableError


class EntrypointTests(unittest.TestCase):
    """保证普通入口使用相同执行器并关闭事件流。"""

    def setUp(self):
        self.scope = dict(workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4())

    def test_collects_text_and_passes_identity(self):
        received = {}

        async def events(question, **scope):
            received.update(question=question, **scope)
            yield "sources", []
            yield "delta", {"text": "第一段"}
            yield "delta", {"text": "第二段"}

        with patch.object(service, "stream_agent", events):
            result = service.run_agent("你好", **self.scope)
        self.assertEqual(result.answer, "第一段第二段")
        self.assertIsNone(result.draft)
        self.assertEqual(received, dict(question="你好", **self.scope))

    def test_collects_structured_draft(self):
        draft = dict(
            id=str(uuid4()),
            version=1,
            expires_at="2099-01-01T00:00:00Z",
            status="draft",
            product_id=str(uuid4()),
            product_name="设备",
            product_sku="A1",
            subject="故障",
            description="无法开机",
            evidence_ids=[],
        )

        async def events(*args, **kwargs):
            yield "draft", draft
            yield "delta", {"text": "草稿已整理"}

        with patch.object(service, "stream_agent", events):
            result = service.run_agent("整理草稿", **self.scope)
        self.assertEqual(result.draft.product_name, "设备")
        self.assertEqual(result.answer, "草稿已整理")

    def test_error_propagates_and_generator_closes(self):
        closed = []

        async def events(*args, **kwargs):
            try:
                yield "delta", {"text": "部分内容"}
                raise AgentUnavailableError("模拟模型不可用")
            finally:
                closed.append(True)

        with patch.object(service, "stream_agent", events):
            with self.assertRaises(AgentUnavailableError):
                service.run_agent("你好", **self.scope)
        self.assertEqual(closed, [True])


if __name__ == "__main__":
    unittest.main(verbosity=2)
