"""文档列表权限与分页检查，模拟数据库，不连接外部服务。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError
from app.modules.knowledge.services import document as service
from app.modules.knowledge.services import knowledge_base as base_service
from app.modules.workspaces.exceptions import WorkspaceNotFoundError


class DocumentListTests(unittest.TestCase):
    def test_visibility_and_query_scope(self):
        ids = {name: uuid4() for name in ("workspace_id", "knowledge_base_id", "user_id")}
        cases = (
            ("member", "workspace", True),
            ("member", "managers", False),
            ("owner", "managers", True),
            ("admin", "managers", True),
            ("member", None, False),
        )
        for role, visibility, allowed in cases:
            with self.subTest(role=role, visibility=visibility):
                base = SimpleNamespace(visibility=visibility) if visibility is not None else None
                with (
                    patch.object(base_service, "require_workspace_member", return_value=SimpleNamespace(role=role)),
                    patch.object(
                        base_service.knowledge_base_repository, "get_knowledge_base", return_value=base
                    ) as lookup,
                    patch.object(service.document_repository, "list_documents", return_value=[]) as query,
                    patch.object(service.document_repository, "count_documents", return_value=0) as count,
                ):
                    session = MagicMock()
                    if allowed:
                        result = service.list_documents(session, **ids, page=2, page_size=10)
                        self.assertEqual((result.items, result.total, result.page, result.page_size), ([], 0, 2, 10))
                        query.assert_called_once_with(
                            session,
                            workspace_id=ids["workspace_id"],
                            knowledge_base_id=ids["knowledge_base_id"],
                            offset=10,
                            limit=10,
                        )
                        count.assert_called_once_with(
                            session, workspace_id=ids["workspace_id"], knowledge_base_id=ids["knowledge_base_id"]
                        )
                    else:
                        with self.assertRaises(KnowledgeBaseNotFoundError):
                            service.list_documents(session, **ids)
                        query.assert_not_called()
                        count.assert_not_called()
                    lookup.assert_called_once_with(
                        session, workspace_id=ids["workspace_id"], knowledge_base_id=ids["knowledge_base_id"]
                    )

    def test_outsider_stops_before_knowledge_base_lookup(self):
        with (
            patch.object(base_service, "require_workspace_member", side_effect=WorkspaceNotFoundError("denied")),
            patch.object(base_service.knowledge_base_repository, "get_knowledge_base") as lookup,
            patch.object(service.document_repository, "list_documents") as query,
        ):
            with self.assertRaises(WorkspaceNotFoundError):
                service.list_documents(MagicMock(), workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4())
            lookup.assert_not_called()
            query.assert_not_called()


if __name__ == "__main__":
    unittest.main()
