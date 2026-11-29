"""预览 HTTP 契约验证：替换身份、会话和业务，不连接数据库或云端。"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.web.exception_handlers import register_exception_handlers
from app.db.session import get_db
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.knowledge.api import documents
from app.modules.knowledge.exceptions import DocumentNotFoundError, DocumentPreviewNotReadyError
from app.modules.knowledge.schemas.document import DocumentPreviewResponse
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


class DocumentPreviewApiTests(unittest.TestCase):
    def setUp(self):
        self.ids = {
            name: uuid4() for name in ("workspace_id", "knowledge_base_id", "document_id", "version_id", "user_id")
        }
        self.app = FastAPI()
        register_exception_handlers(self.app)
        self.app.include_router(documents.router, prefix="/api/v1")
        self.session = object()
        self.app.dependency_overrides[get_db] = lambda: self.session
        self.app.dependency_overrides[documents.require_current_user] = lambda: SimpleNamespace(id=self.ids["user_id"])
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.url = "/api/v1/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}/documents/{document_id}/versions/{version_id}/preview".format(
            **self.ids
        )
        replacement = patch.object(documents.document_service, "get_document_preview")
        self.preview = replacement.start()
        self.addCleanup(replacement.stop)

    def test_success_no_csrf_required(self):
        self.preview.return_value = DocumentPreviewResponse(
            document_id=self.ids["document_id"],
            version_id=self.ids["version_id"],
            filename="manual.pdf",
            content=ParsedDocument(parser_version="test-v1", blocks=[ParsedBlock(text="# manual")]),
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["content"]["blocks"][0]["text"], "# manual")
        self.preview.assert_called_once_with(self.session, **self.ids)

    def test_domain_errors(self):
        for error, status in ((DocumentNotFoundError("missing"), 404), (DocumentPreviewNotReadyError("waiting"), 409)):
            self.preview.side_effect = error
            response = self.client.get(self.url)
            self.assertEqual(response.status_code, status)
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_login_required(self):
        def denied():
            raise LoginRequiredError("请先登录")

        self.app.dependency_overrides[documents.require_current_user] = denied
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.preview.assert_not_called()

    def test_invalid_id(self):
        response = self.client.get(self.url.replace(str(self.ids["version_id"]), "invalid"))
        self.assertEqual(response.status_code, 422)
        self.preview.assert_not_called()

    def test_versions_success(self):
        url = self.url.split("/versions/")[0] + "/versions"
        with patch.object(documents.document_service, "list_document_versions", return_value=[]) as versions:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), [])
            self.assertEqual(response.headers["cache-control"], "no-store")
            versions.assert_called_once_with(
                self.session, **{key: value for key, value in self.ids.items() if key != "version_id"}
            )

    def test_versions_missing_document(self):
        url = self.url.split("/versions/")[0] + "/versions"
        with patch.object(
            documents.document_service, "list_document_versions", side_effect=DocumentNotFoundError("missing")
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_versions_requires_login(self):
        def denied():
            raise LoginRequiredError("请先登录")

        self.app.dependency_overrides[documents.require_current_user] = denied
        with patch.object(documents.document_service, "list_document_versions") as versions:
            response = self.client.get(self.url.split("/versions/")[0] + "/versions")
            self.assertEqual(response.status_code, 401)
            versions.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
