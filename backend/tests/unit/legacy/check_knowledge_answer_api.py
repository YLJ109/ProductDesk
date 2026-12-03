"""验证问答 HTTP 接口与真实服务编排；外部服务均模拟。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.web import dependencies
from app.common.web.exception_handlers import register_exception_handlers
from app.core.config import get_settings
from app.db.session import get_db
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.knowledge.api.knowledge_bases import router
from app.modules.knowledge.services import retrieval as service


class AnswerApiTests(unittest.TestCase):
    def setUp(self):
        self.workspace_id, self.base_id, self.user_id = [uuid4() for _ in range(3)]
        self.session = MagicMock()
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        register_exception_handlers(app)
        app.dependency_overrides[get_db] = lambda: self.session
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.client.cookies.set(get_settings().session_cookie_name, "test-session")
        self.url = f"/api/v1/workspaces/{self.workspace_id}/knowledge-bases/{self.base_id}/ask"
        self.headers = {"X-CSRF-Token": "x" * 43}
        user = CurrentUserResponse(id=self.user_id, email="reader@example.com")
        self.login = self.mock(dependencies.session_service, "get_current_user", user)
        self.mock(dependencies.session_service, "get_session_csrf", "x" * 43)
        self.parent = SimpleNamespace(id=uuid4(), version_id=uuid4(), title="上传", content="点击上传按钮。")
        self.search = self.mock(service, "search_parent_chunks", [self.parent])
        self.generate = self.mock(service, "generate_answer", "点击上传按钮。[1]")
        self.permission = self.mock(service, "require_readable_knowledge_base", None)
        self.fetch = self.mock(service.document_repository, "get_parent_chunks", [self.parent])

    def mock(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def ask(self, body=None, headers=None):
        return self.client.post(
            self.url,
            json=body if body is not None else {"query": " 如何上传？ "},
            headers=self.headers if headers is None else headers,
        )

    def test_retired_routes_do_not_generate(self):
        for suffix in ("", "/stream"):
            response = self.client.post(self.url + suffix, json={"query": "问题"}, headers=self.headers)
            self.assertEqual(response.status_code, 410, response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.search.assert_not_called()
        self.generate.assert_not_called()

    def test_login_required(self):
        self.login.side_effect = LoginRequiredError("未登录")
        self.assertEqual(self.ask().status_code, 401)
        self.search.assert_not_called()

    def test_csrf_required(self):
        for headers in ({}, {"X-CSRF-Token": "z" * 43}):
            self.assertEqual(self.ask(headers=headers).status_code, 403)
        self.search.assert_not_called()

    def test_untrusted_origin(self):
        headers = {**self.headers, "Origin": "https://untrusted.invalid"}
        self.assertEqual(self.ask(headers=headers).status_code, 403)
        self.search.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
