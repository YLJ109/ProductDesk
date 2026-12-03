"""确认/取消接口模拟测试，保留真实登录和 CSRF 依赖。"""

import importlib
import unittest
from datetime import UTC, datetime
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
from app.modules.tickets.exceptions import TicketDraftConflictError, TicketDraftNotFoundError
from app.modules.tickets.schemas import TicketDraftActionResult, TicketRead


class TicketApiTests(unittest.TestCase):
    def setUp(self):
        api = importlib.import_module("app.modules.tickets.api.drafts")
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), draft_id=uuid4())
        self.session = MagicMock()
        app = FastAPI()
        app.include_router(api.router, prefix="/api/v1")
        register_exception_handlers(app)
        app.dependency_overrides[get_db] = lambda: self.session
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.client.cookies.set(get_settings().session_cookie_name, "test-session")
        self.headers = {"X-CSRF-Token": "x" * 43}
        self.url = f"/api/v1/workspaces/{self.scope['workspace_id']}/knowledge-bases/{self.scope['knowledge_base_id']}/ticket-drafts/{self.scope['draft_id']}"
        self.login = self.mock(
            dependencies.session_service,
            "get_current_user",
            CurrentUserResponse(id=self.scope["user_id"], email="reader@example.com"),
        )
        self.mock(dependencies.session_service, "get_session_csrf", "x" * 43)
        self.receipt = TicketRead(
            id=uuid4(),
            source_draft_id=self.scope["draft_id"],
            subject="开机故障",
            status="open",
            created_at=datetime.now(UTC),
        )
        self.confirm = self.mock(api.confirmation_service, "confirm_ticket_draft", self.receipt)
        self.cancel = self.mock(
            api.confirmation_service,
            "cancel_ticket_draft",
            TicketDraftActionResult(id=self.scope["draft_id"], version=1, status="cancelled"),
        )

    def mock(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def post(self, action, body=None, headers=None):
        return self.client.post(
            f"{self.url}/{action}",
            json={"version": 1} if body is None else body,
            headers=self.headers if headers is None else headers,
        )

    def test_confirm_and_cancel_scope(self):
        for action, handler in (("confirm", self.confirm), ("cancel", self.cancel)):
            response = self.post(action)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(handler.call_args.kwargs, self.scope)
            self.assertEqual(handler.call_args.args[1].version, 1)

    def test_repeat_confirmation_receipt(self):
        self.assertEqual(self.post("confirm").json(), self.post("confirm").json())
        # 此项仅检查接口可返回同一回执；数据库幂等由业务层和唯一约束负责。

    def test_csrf_and_login(self):
        self.assertEqual(self.post("confirm", headers={}).status_code, 403)
        self.login.side_effect = LoginRequiredError("未登录")
        self.assertEqual(self.post("cancel").status_code, 401)
        self.confirm.assert_not_called()
        self.cancel.assert_not_called()

    def test_reject_modified_content_and_bad_version(self):
        for body in ({}, {"version": 0}, {"version": 1, "subject": "篡改标题"}):
            self.assertEqual(self.post("confirm", body=body).status_code, 422)
        self.confirm.assert_not_called()

    def test_safe_error_responses(self):
        for error, code, detail in (
            (TicketDraftNotFoundError("内部细节"), 404, "草稿不存在或不可访问"),
            (TicketDraftConflictError("草稿已过期，请重新生成"), 409, "草稿已过期，请重新生成"),
        ):
            self.confirm.side_effect = error
            response = self.post("confirm")
            self.assertEqual(response.status_code, code)
            self.assertEqual(response.json(), {"detail": detail})
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_main_router_registration(self):
        from app.api.router import api_router

        app = FastAPI()
        app.include_router(api_router)
        paths = app.openapi()["paths"]
        base = "/api/v1/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}/ticket-drafts/{draft_id}"
        for action in ("confirm", "cancel"):
            self.assertIn("post", paths[f"{base}/{action}"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
