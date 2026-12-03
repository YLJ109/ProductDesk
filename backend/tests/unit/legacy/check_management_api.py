"""管理接口认证/CSRF/输入校验模拟检查，不写数据库。"""

import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.router import api_router
from app.common.web import dependencies
from app.common.web.exception_handlers import register_exception_handlers
from app.core.config import get_settings
from app.db.session import get_db
from app.modules.auth.schemas.auth import CurrentUserResponse


class ManagementApiTests(unittest.TestCase):
    """复用真实依赖链，业务函数模拟，避免未经鉴权执行修改。"""

    def setUp(self):
        self.wid, self.kid, self.cid, self.did = [uuid4() for _ in range(4)]
        self.app = FastAPI()
        self.app.include_router(api_router)
        register_exception_handlers(self.app)
        self.app.dependency_overrides[get_db] = lambda: MagicMock()
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)
        self.client.cookies.set(get_settings().session_cookie_name, "test")
        user = CurrentUserResponse(id=uuid4(), email="manager@example.com")
        for name, value in (("get_current_user", user), ("get_session_csrf", "x" * 43)):
            patcher = patch.object(dependencies.session_service, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.root = f"/api/v1/workspaces/{self.wid}"
        self.base = f"{self.root}/knowledge-bases/{self.kid}"
        self.headers = {"X-CSRF-Token": "x" * 43}

    def test_all_new_mutations_require_csrf(self):
        cases = [
            ("DELETE", self.root, None),
            ("DELETE", self.base, None),
            ("DELETE", f"{self.base}/documents/{self.did}", None),
            ("DELETE", f"{self.base}/conversations/{self.cid}", None),
            ("POST", f"{self.root}/leave", None),
            ("POST", f"{self.root}/transfer", {"target_user_id": str(uuid4())}),
            ("POST", f"{self.root}/invitations/{uuid4()}/revoke", None),
            ("PATCH", f"{self.root}/tickets/{uuid4()}", {"version": 1, "note": "测试"}),
        ]
        for method, path, body in cases:
            with self.subTest(path=path):
                self.assertEqual(self.client.request(method, path, json=body).status_code, 403)

    def test_invalid_names_and_extra_identity_are_rejected(self):
        cases = [
            (self.root, {"name": " "}),
            (self.base, {"name": "x" * 101}),
            (f"{self.base}/documents/{self.did}", {"name": "标题", "user_id": str(uuid4())}),
            (f"{self.base}/conversations/{self.cid}", {"title": " "}),
        ]
        for path, body in cases:
            with self.subTest(path=path):
                self.assertEqual(self.client.patch(path, json=body, headers=self.headers).status_code, 422)

    def test_delete_passes_server_identity_and_responds_204(self):
        from app.modules.conversations import service

        with patch.object(service, "manage_conversation") as manage:
            response = self.client.delete(f"{self.base}/conversations/{self.cid}", headers=self.headers)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertTrue(manage.call_args.kwargs["delete"])
        self.assertEqual(manage.call_args.kwargs["workspace_id"], self.wid)
        self.assertIn("user_id", manage.call_args.kwargs)

    def test_routes_have_unique_operation_ids(self):
        operations = [
            operation["operationId"]
            for path in self.app.openapi()["paths"].values()
            for method, operation in path.items()
            if method in ("get", "post", "patch", "delete")
        ]
        self.assertEqual(len(operations), len(set(operations)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
