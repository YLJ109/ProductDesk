"""验证检索接口；模拟数据库、登录存储和向量服务。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.web import dependencies
from app.core.config import get_settings
from app.db.session import get_db
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.knowledge.api.knowledge_bases import router
from app.modules.knowledge.services import retrieval as service


class SearchApiTests(unittest.TestCase):
    def setUp(self):
        self.workspace_id, self.base_id, self.user_id = [uuid4() for _ in range(3)]
        self.session = MagicMock()
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: self.session
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.client.cookies.set(get_settings().session_cookie_name, "test-session")
        self.url = f"/api/v1/workspaces/{self.workspace_id}/knowledge-bases/{self.base_id}/search"
        self.headers = {"X-CSRF-Token": "x" * 43}
        user = CurrentUserResponse(id=self.user_id, email="reader@example.com")
        self.login = self.mock(dependencies.session_service, "get_current_user", user)
        self.mock(dependencies.session_service, "get_session_csrf", "x" * 43)
        self.search = self.mock(service, "search_parent_chunks", [])

    def mock(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def test_result_and_scope(self):
        hit = SimpleNamespace(id=uuid4(), version_id=uuid4(), title="上传", content="选择文件上传。", secret="hidden")
        self.search.return_value = [hit]
        response = self.client.post(self.url, json={"query": "  如何上传？  "}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json(),
            [{"id": str(hit.id), "version_id": str(hit.version_id), "title": "上传", "content": "选择文件上传。"}],
        )
        self.search.assert_called_once_with(
            self.session,
            workspace_id=self.workspace_id,
            knowledge_base_id=self.base_id,
            user_id=self.user_id,
            query="如何上传？",
            top_k=5,
        )

    def test_empty_result(self):
        response = self.client.post(self.url, json={"query": "上传", "top_k": 3}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), [])

    def test_invalid_body(self):
        bodies = [
            {},
            {"query": "   "},
            {"query": "x" * 2001},
            {"query": "上传", "top_k": 0},
            {"query": "上传", "top_k": 101},
            {"query": "上传", "workspace_id": str(uuid4())},
        ]
        for body in bodies:
            with self.subTest(body=str(body)[:80]):
                response = self.client.post(self.url, json=body, headers=self.headers)
                self.assertEqual(response.status_code, 422, response.text)
        self.search.assert_not_called()

    def test_requires_login(self):
        self.login.side_effect = LoginRequiredError("未登录")
        response = self.client.post(self.url, json={"query": "上传"}, headers=self.headers)
        self.assertEqual(response.status_code, 401, response.text)
        self.search.assert_not_called()

    def test_requires_csrf(self):
        for headers in ({}, {"X-CSRF-Token": "z" * 43}):
            response = self.client.post(self.url, json={"query": "上传"}, headers=headers)
            self.assertEqual(response.status_code, 403, response.text)
        self.search.assert_not_called()

    def test_rejects_untrusted_origin(self):
        headers = {**self.headers, "Origin": "https://untrusted.invalid"}
        response = self.client.post(self.url, json={"query": "上传"}, headers=headers)
        self.assertEqual(response.status_code, 403, response.text)
        self.search.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
