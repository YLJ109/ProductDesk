"""版本列表业务测试：模拟数据库查询，不访问真实服务。"""

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge.exceptions import DocumentNotFoundError, KnowledgeBaseNotFoundError
from app.modules.knowledge.services import document as service
from app.modules.knowledge.services import knowledge_base as base_service
from app.modules.workspaces.exceptions import WorkspaceNotFoundError


class DocumentVersionsTests(unittest.TestCase):
    def setUp(self):
        self.ids = {name: uuid4() for name in ("workspace_id", "knowledge_base_id", "document_id", "user_id")}
        self.session = MagicMock()
        self.member = self.replace(base_service, "require_workspace_member", SimpleNamespace(role="member"))
        self.base = self.replace(
            base_service.knowledge_base_repository, "get_knowledge_base", SimpleNamespace(visibility="members")
        )
        self.document = self.replace(
            service.document_repository,
            "get_document_by_id",
            SimpleNamespace(knowledge_base_id=self.ids["knowledge_base_id"]),
        )
        self.versions = self.replace(service.document_repository, "list_document_versions", [])

    def replace(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def run_list(self):
        return service.list_document_versions(self.session, **self.ids)

    def test_response_hides_storage(self):
        now = datetime.now(UTC)
        version = SimpleNamespace(
            id=uuid4(),
            document_id=self.ids["document_id"],
            status="parsing",
            created_at=now,
            updated_at=now,
            object_key="private-source",
            parsed_object_key="private-result",
        )
        self.versions.return_value = [version]
        result = self.run_list()
        self.assertEqual(result[0].id, version.id)
        self.assertNotIn("private-", result[0].model_dump_json())
        self.versions.assert_called_once_with(
            self.session, workspace_id=self.ids["workspace_id"], document_id=self.ids["document_id"]
        )
        self.session.begin.return_value.__exit__.assert_called_once()

    def test_empty_list(self):
        self.assertEqual(self.run_list(), [])

    def test_outsider(self):
        self.member.side_effect = WorkspaceNotFoundError("denied")
        with self.assertRaises(WorkspaceNotFoundError):
            self.run_list()
        self.versions.assert_not_called()

    def test_hidden_or_missing_base(self):
        for base in (None, SimpleNamespace(visibility="managers")):
            self.base.return_value = base
            with self.assertRaises(KnowledgeBaseNotFoundError):
                self.run_list()
        self.versions.assert_not_called()

    def test_managers_can_read_internal_base(self):
        self.base.return_value.visibility = "managers"
        for role in ("owner", "admin"):
            self.member.return_value.role = role
            self.assertEqual(self.run_list(), [])

    def test_missing_or_wrong_document(self):
        for document in (None, SimpleNamespace(knowledge_base_id=uuid4())):
            self.document.return_value = document
            with self.assertRaises(DocumentNotFoundError):
                self.run_list()
        self.versions.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
