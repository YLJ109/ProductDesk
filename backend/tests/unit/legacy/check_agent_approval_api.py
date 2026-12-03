"""审批 HTTP 合同及真实认证依赖路径检查；会话、数据库和审批服务使用模拟。"""

import importlib
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.web import dependencies, exception_handlers
from app.core.config import get_settings
from app.db.session import get_db
from app.modules.agent.exceptions import AgentRunConflictError, AgentRunNotFoundError
from app.modules.agent.schemas import AgentApprovalResult, AgentRunRead
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.auth.schemas.auth import CurrentUserResponse

agent_api = importlib.import_module("app.modules.agent.router")


class ApprovalApiTests(unittest.TestCase):
    def setUp(self):
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), conversation_id=uuid4())
        now = datetime.now(UTC)
        self.run = AgentRunRead(
            id=uuid4(),
            conversation_id=self.scope["conversation_id"],
            request_id=uuid4(),
            status="waiting",
            graph_version=1,
            ticket_draft_id=uuid4(),
            draft_version=3,
            error_code=None,
            expires_at=now + timedelta(hours=1),
            created_at=now,
            updated_at=now,
        )
        self.session = MagicMock()
        app = FastAPI()
        app.include_router(agent_api.router, prefix="/api/v1")
        exception_handlers.register_exception_handlers(app)
        app.dependency_overrides[get_db] = lambda: self.session
        self.checkpointer = object()
        app.state.checkpointer = self.checkpointer
        self.app = app
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.client.cookies.set(get_settings().session_cookie_name, "test-session")
        self.headers = {"X-CSRF-Token": "x" * 43}
        self.url = (
            f"/api/v1/workspaces/{self.scope['workspace_id']}/knowledge-bases/{self.scope['knowledge_base_id']}"
            f"/agent/conversations/{self.scope['conversation_id']}/runs/{self.run.id}"
        )
        user = CurrentUserResponse(id=self.scope["user_id"], email="approval@example.com")
        self.login = self.mock(dependencies.session_service, "get_current_user", user)
        self.mock(dependencies.session_service, "get_session_csrf", "x" * 43)
        self.read = self.mock(agent_api.run_service, "get_run", self.run)
        replacement = patch.object(agent_api, "resume_approval", new_callable=AsyncMock)
        self.resume = replacement.start()
        self.addCleanup(replacement.stop)
        self.resume.return_value = AgentApprovalResult(run=self.run.model_copy(update={"status": "cancelled"}))
        replacement = patch.object(agent_api, "prepare_message_approval", new_callable=AsyncMock)
        self.prepare = replacement.start()
        self.addCleanup(replacement.stop)
        self.prepare.return_value = self.run

    def mock(self, obj, name, value):
        replacement = patch.object(obj, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def post(self, body=None, headers=None):
        return self.client.post(
            self.url + "/resume",
            json=body or {"decision": "cancel", "draft_version": 3},
            headers=self.headers if headers is None else headers,
        )

    def test_read_uses_authenticated_scope_and_no_cache(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json()["id"], str(self.run.id))
        self.read.assert_called_once_with(self.session, run_id=self.run.id, **self.scope)

    def test_resume_uses_application_checkpoint_and_authenticated_scope(self):
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(response.json()["run"]["status"], "cancelled")
        args, kwargs = self.resume.call_args
        self.assertIs(args[0], self.checkpointer)
        self.assertEqual(args[1].decision, "cancel")
        self.assertEqual(kwargs, dict(run_id=self.run.id, **self.scope))

    def test_forged_fields_and_invalid_decisions_are_rejected(self):
        for body in (
            {"decision": "cancel", "draft_version": 3, "user_id": str(uuid4())},
            {"decision": "confirm", "draft_version": 3, "draft_id": str(uuid4())},
            {"decision": "delete", "draft_version": 3},
            {"decision": "confirm", "draft_version": 0},
        ):
            with self.subTest(body=body):
                self.assertEqual(self.post(body).status_code, 422)
        self.resume.assert_not_awaited()

    def test_login_is_required_for_read_and_resume(self):
        self.login.side_effect = LoginRequiredError("未登录")
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.post().status_code, 401)
        self.read.assert_not_called()
        self.resume.assert_not_awaited()

    def test_resume_requires_csrf(self):
        for headers in ({}, {"X-CSRF-Token": "z" * 43}):
            self.assertEqual(self.post(headers=headers).status_code, 403)
        self.resume.assert_not_awaited()

    def test_cross_site_write_is_rejected(self):
        self.assertEqual(self.post(headers={**self.headers, "Origin": "https://untrusted.invalid"}).status_code, 403)
        self.resume.assert_not_awaited()

    def test_missing_run_is_safe_404(self):
        self.read.side_effect = AgentRunNotFoundError("不应泄露的内部说明")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "执行不存在或不可访问"})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_resume_conflict_is_409(self):
        self.resume.side_effect = AgentRunConflictError("草稿版本已变化")
        response = self.post()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"detail": "草稿版本已变化"})
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_checkpoint_not_ready_is_503(self):
        del self.app.state.checkpointer
        self.assertEqual(self.post().status_code, 503)
        self.resume.assert_not_awaited()

    def test_prepare_uses_message_request_id_and_authenticated_scope(self):
        url = self.url.rsplit("/runs/", 1)[0] + "/approval"
        response = self.client.post(url, json={"request_id": str(self.run.request_id)}, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["id"], str(self.run.id))
        self.prepare.assert_awaited_once_with(self.checkpointer, request_id=self.run.request_id, **self.scope)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_prepare_rejects_client_selected_draft(self):
        url = self.url.rsplit("/runs/", 1)[0] + "/approval"
        response = self.client.post(
            url, json={"request_id": str(self.run.request_id), "draft_id": str(uuid4())}, headers=self.headers
        )
        self.assertEqual(response.status_code, 422)
        self.prepare.assert_not_awaited()

    def test_routes_are_registered_in_application_router(self):
        from app.api.router import api_router

        app = FastAPI()
        app.include_router(api_router)
        path = (
            "/api/v1/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}"
            "/agent/conversations/{conversation_id}/runs/{run_id}"
        )
        paths = app.openapi()["paths"]
        self.assertIn("get", paths[path])
        self.assertIn("post", paths[path + "/resume"])
        self.assertIn("post", paths[path.rsplit("/runs/", 1)[0] + "/approval"])


def main():
    if not hasattr(agent_api, "prepare_agent_run"):
        raise SystemExit("请先保存本轮消息审批准备入口及导入。")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ApprovalApiTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    print("通过：12 项审批 HTTP 检查；真实认证依赖路径，登录会话与业务服务模拟。")


if __name__ == "__main__":
    main()
