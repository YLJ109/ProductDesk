"""预览业务验证：模拟查询和存储，不连接数据库或云端。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.integrations.exceptions import FileStorageError
from app.modules.knowledge.exceptions import (
    DocumentNotFoundError,
    DocumentPreviewNotReadyError,
    KnowledgeBaseNotFoundError,
)
from app.modules.knowledge.services import document as service
from app.modules.knowledge.services import knowledge_base as base_service
from app.modules.workspaces.exceptions import WorkspaceNotFoundError


class DocumentPreviewTests(unittest.TestCase):
    def setUp(self):
        self.ids = {
            name: uuid4() for name in ("workspace_id", "knowledge_base_id", "document_id", "version_id", "user_id")
        }
        self.session = MagicMock()
        self.inside_transaction = False
        self.session.begin.return_value.__enter__.side_effect = lambda: setattr(self, "inside_transaction", True)
        self.session.begin.return_value.__exit__.side_effect = lambda *args: setattr(self, "inside_transaction", False)
        self.member = self.mock(base_service, "require_workspace_member", SimpleNamespace(role="member"))
        self.base = self.mock(
            base_service.knowledge_base_repository, "get_knowledge_base", SimpleNamespace(visibility="members")
        )
        self.document = self.mock(
            service.document_repository,
            "get_document_by_id",
            SimpleNamespace(knowledge_base_id=self.ids["knowledge_base_id"], filename="manual.pdf"),
        )
        self.version = self.mock(
            service.document_repository,
            "get_document_version",
            SimpleNamespace(
                document_id=self.ids["document_id"],
                status="parsing",
                parsed_object_key="server-key",
                parser_version="mineru-vlm-v1",
            ),
        )
        self.read = self.mock(service.storage, "read_parsed_content", b"")
        self.read.side_effect = self.read_content
        self.raw = b'{"parser_version":"mineru-vlm-v1","blocks":[{"text":"manual"}]}'

    def mock(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def read_content(self, key):
        self.assertFalse(self.inside_transaction, "文件读取必须在事务结束后")
        self.assertEqual(key, "server-key")
        return self.raw

    def preview(self):
        return service.get_document_preview(self.session, **self.ids)

    def test_success(self):
        result = self.preview()
        self.assertEqual(result.document_id, self.ids["document_id"])
        self.assertEqual(result.content.blocks[0].text, "manual")
        self.assertNotIn("server-key", result.model_dump_json())
        self.document.assert_called_once_with(
            self.session, workspace_id=self.ids["workspace_id"], document_id=self.ids["document_id"]
        )
        self.version.assert_called_once_with(
            self.session, workspace_id=self.ids["workspace_id"], version_id=self.ids["version_id"]
        )

    def test_outsider_denied_before_read(self):
        self.member.side_effect = WorkspaceNotFoundError("denied")
        with self.assertRaises(WorkspaceNotFoundError):
            self.preview()
        self.base.assert_not_called()
        self.read.assert_not_called()

    def test_hidden_base(self):
        for base in (None, SimpleNamespace(visibility="managers")):
            self.base.return_value = base
            with self.assertRaises(KnowledgeBaseNotFoundError):
                self.preview()
        self.read.assert_not_called()
        self.base.return_value = SimpleNamespace(visibility="managers")
        for role in ("owner", "admin"):
            self.member.return_value = SimpleNamespace(role=role)
            self.preview()

    def test_wrong_document_or_version(self):
        original_document, original_version = self.document.return_value, self.version.return_value
        for document, version in (
            (None, original_version),
            (SimpleNamespace(knowledge_base_id=uuid4()), original_version),
            (original_document, None),
            (original_document, SimpleNamespace(document_id=uuid4())),
        ):
            self.document.return_value, self.version.return_value = document, version
            with self.assertRaises(DocumentNotFoundError):
                self.preview()
        self.read.assert_not_called()

    def test_not_ready(self):
        for status, key in (("uploaded", "server-key"), ("failed", None), ("parsing", None)):
            self.version.return_value.status, self.version.return_value.parsed_object_key = status, key
            with self.assertRaises(DocumentPreviewNotReadyError):
                self.preview()
        self.read.assert_not_called()

    def test_index_failure_keeps_valid_preview(self):
        self.version.return_value.status = "failed"
        result = self.preview()
        self.assertEqual(result.content.blocks[0].text, "manual")

    def test_invalid_content(self):
        for raw in (b"not-json", b"{}", b'{"parser_version":"other","blocks":[{"text":"manual"}]}'):
            self.raw = raw
            with self.assertRaises(FileStorageError):
                self.preview()


if __name__ == "__main__":
    unittest.main(verbosity=2)
