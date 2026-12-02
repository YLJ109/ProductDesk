"""历史来源恢复模拟检查，不连接数据库或向量库。"""

import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4


class HistorySourcesTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.conversations.service")
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4())
        self.session = MagicMock()
        self.parent = SimpleNamespace(
            id=uuid4(), version_id=uuid4(), title="上传说明", content="当前有效正文，不应全部返回"
        )
        self.record = SimpleNamespace(
            id=uuid4(),
            sources=[dict(id=str(self.parent.id), version_id=str(self.parent.version_id), number=3, content_length=6)],
        )
        replacement = patch.object(self.service.document_repository, "get_parent_chunks", return_value=[self.parent])
        self.parents = replacement.start()
        self.addCleanup(replacement.stop)

    def read(self):
        return self.service._read_references(self.session, [self.record], **self.scope)

    def test_restores_original_number_and_excerpt_length(self):
        result = self.read()[self.record.id]
        self.assertEqual(result[0].number, 3)
        self.assertEqual(result[0].content, self.parent.content[:6])
        self.parents.assert_called_once_with(self.session, **self.scope, parent_ids=[self.parent.id])

    def test_unavailable_or_changed_version_is_hidden(self):
        self.parents.return_value = []
        self.assertEqual(self.read()[self.record.id], [])
        self.parents.return_value = [self.parent]
        self.parent.version_id = uuid4()
        self.assertEqual(self.read()[self.record.id], [])

    def test_duplicate_ids_are_queried_once(self):
        another = SimpleNamespace(id=uuid4(), sources=self.record.sources)
        self.service._read_references(self.session, [self.record, another], **self.scope)
        self.parents.assert_called_once_with(self.session, **self.scope, parent_ids=[self.parent.id])

    def test_empty_or_invalid_old_metadata_does_not_break_history(self):
        self.record.sources = [{"id": "bad"}]
        self.assertEqual(self.read()[self.record.id], [])
        self.parents.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
