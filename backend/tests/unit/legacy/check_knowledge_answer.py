"""检查问答编排；不访问数据库、Milvus 或模型。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge.exceptions import DocumentNotFoundError, KnowledgeBaseNotFoundError
from app.modules.knowledge.services import retrieval as service


class KnowledgeAnswerTests(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.scope = {key: uuid4() for key in ("workspace_id", "knowledge_base_id", "user_id")}
        self.parent = SimpleNamespace(id=uuid4(), version_id=uuid4(), title="上传", content="点击上传按钮。")
        self.search = self.mock(service, "search_parent_chunks", [self.parent])
        self.generate = self.mock(service, "generate_answer", "点击上传按钮。[1]")
        self.permission = self.mock(service, "require_readable_knowledge_base", None)
        self.fetch = self.mock(service.document_repository, "get_parent_chunks", [self.parent])
        self.mock(service, "get_settings", SimpleNamespace(rag_context_max_chars=8))

    def mock(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def ask(self):
        return service.answer_knowledge_base(self.session, **self.scope, query="如何上传？", top_k=5)

    def test_answer_and_source(self):
        result = self.ask()
        self.assertEqual(result.answer, "点击上传按钮。[1]")
        self.assertEqual(result.sources[0].number, 1)
        self.assertEqual(result.sources[0].id, self.parent.id)
        self.assertIn(result.sources[0].content, self.generate.call_args.args[1])
        self.search.assert_called_once_with(self.session, **self.scope, query="如何上传？", top_k=5)

    def test_context_budget(self):
        self.parent.content = "长" * 20
        self.search.return_value = [self.parent, self.parent]
        result = self.ask()
        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0].content, "长" * 8)
        self.assertNotIn("长" * 9, self.generate.call_args.args[1])

    def test_empty_result(self):
        self.search.return_value = []
        result = self.ask()
        self.assertEqual(result.sources, [])
        self.generate.assert_not_called()

    def test_permission_revoked(self):
        self.permission.side_effect = KnowledgeBaseNotFoundError("权限已撤销")
        with self.assertRaises(KnowledgeBaseNotFoundError):
            self.ask()

    def test_version_changed(self):
        self.fetch.return_value = []
        with self.assertRaises(DocumentNotFoundError):
            self.ask()

    def test_generation_failure(self):
        self.generate.side_effect = RuntimeError("模型不可用")
        with self.assertRaisesRegex(RuntimeError, "模型不可用"):
            self.ask()


if __name__ == "__main__":
    if not hasattr(service, "answer_knowledge_base"):
        raise SystemExit("请先保存本轮配置、响应类型、服务函数和导入，再运行本脚本。")
    unittest.main(verbosity=2)
