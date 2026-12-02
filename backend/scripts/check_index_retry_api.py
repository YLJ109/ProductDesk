"""检查索引重试 HTTP 与业务编排；不修改真实数据或投递队列。"""

import unittest
from datetime import UTC, datetime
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
from app.modules.knowledge.api.jobs import router
from app.modules.knowledge.services import job as service
from app.modules.workspaces.exceptions import WorkspacePermissionError


class IndexRetryApiTests(unittest.TestCase):
    def mock(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def setUp(self):
        self.workspace, self.user, self.version, self.job_id = [uuid4() for _ in range(4)]
        self.session = MagicMock()
        now = datetime.now(UTC)
        self.job = SimpleNamespace(
            id=self.job_id,
            workspace_id=self.workspace,
            document_version_id=self.version,
            type="index_document",
            status="failed",
            attempt=1,
            progress=0,
            error_code="index_failed",
            created_at=now,
            updated_at=now,
        )
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        register_exception_handlers(app)
        app.dependency_overrides[get_db] = lambda: self.session
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.client.cookies.set(get_settings().session_cookie_name, "test-session")
        self.headers = {"X-CSRF-Token": "x" * 43}
        self.url = f"/api/v1/workspaces/{self.workspace}/jobs/{self.job_id}/retry-index"
        user = CurrentUserResponse(id=self.user, email="index-test@example.com")
        self.login = self.mock(dependencies.session_service, "get_current_user", user)
        self.mock(dependencies.session_service, "get_session_csrf", "x" * 43)
        self.manager = self.mock(service, "require_workspace_manager", None)
        self.mock(service, "require_workspace_member", SimpleNamespace(role="owner"))
        self.lookup = self.mock(service.job_repository, "get_job_by_id", self.job)
        self.base = self.mock(service.job_repository, "get_job_knowledge_base", SimpleNamespace(visibility="managers"))
        self.mock(service.job_repository, "get_index_job_by_version", self.job)
        self.requeue = self.mock(service.job_repository, "requeue_failed_index_job", self.job)
        self.reset = self.mock(service.document_repository, "reset_failed_document_index", True)
        self.dispatch = self.mock(service, "enqueue_index_job", None)
        self.session.refresh.side_effect = lambda job: setattr(job, "status", "queued")

    def post(self, headers=None):
        return self.client.post(self.url, headers=self.headers if headers is None else headers)

    def test_success_commits_before_dispatch(self):
        def dispatch(**kwargs):
            self.session.begin.return_value.__exit__.assert_called_once_with(None, None, None)

        self.dispatch.side_effect = dispatch
        response = self.post()
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.json()["status"], "queued")
        self.dispatch.assert_called_once_with(workspace_id=self.workspace, job_id=self.job_id)
        self.manager.assert_called_once_with(self.session, workspace_id=self.workspace, user_id=self.user)

    def test_query_without_csrf(self):
        url = f"/api/v1/workspaces/{self.workspace}/jobs/by-version/{self.version}/index"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_login_required(self):
        self.login.side_effect = LoginRequiredError("未登录")
        self.assertEqual(self.post().status_code, 401)
        self.dispatch.assert_not_called()

    def test_csrf_required(self):
        self.assertEqual(self.post({}).status_code, 403)
        self.manager.assert_not_called()
        self.dispatch.assert_not_called()

    def test_manager_required(self):
        self.manager.side_effect = WorkspacePermissionError("仅管理员可重试")
        self.assertEqual(self.post().status_code, 403)
        self.requeue.assert_not_called()

    def test_missing_document(self):
        self.base.return_value = None
        self.assertEqual(self.post().status_code, 404)
        self.dispatch.assert_not_called()

    def test_wrong_state_or_type(self):
        for kind, state in (
            ("parse_document", "failed"),
            ("index_document", "running"),
            ("index_document", "succeeded"),
        ):
            self.job.type, self.job.status = kind, state
            self.assertEqual(self.post().status_code, 409)
        self.dispatch.assert_not_called()

    def test_concurrent_retry_conflict(self):
        self.requeue.return_value = None
        self.assertEqual(self.post().status_code, 409)
        self.reset.assert_not_called()
        self.dispatch.assert_not_called()

    def test_invalid_version_rolls_back(self):
        self.reset.return_value = False
        self.assertEqual(self.post().status_code, 409)
        self.assertIsNotNone(self.session.begin.return_value.__exit__.call_args.args[0])
        self.dispatch.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
