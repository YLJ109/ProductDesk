"""重试 HTTP/CSRF 验证：保留真实依赖检查，替换认证后端与业务，不连接 Redis/数据库。"""

import unittest
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.web import dependencies
from app.common.web.exception_handlers import register_exception_handlers
from app.db.session import get_db
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.knowledge.api import jobs
from app.modules.knowledge.exceptions import JobRetryConflictError
from app.modules.knowledge.schemas.job import JobRead
from app.modules.workspaces.exceptions import WorkspacePermissionError


class ParseRetryApiTests(unittest.TestCase):
    def setUp(self):
        self.workspace_id, self.job_id, self.user_id = (uuid4() for _ in range(3))
        app = FastAPI()
        register_exception_handlers(app)
        app.include_router(jobs.router, prefix="/api/v1")
        self.session = object()
        app.dependency_overrides[get_db] = lambda: self.session
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.url = f"/api/v1/workspaces/{self.workspace_id}/jobs/{self.job_id}/retry"
        self.csrf = "a" * 43
        self.auth = self.replace(
            dependencies.session_service,
            "get_current_user",
            CurrentUserResponse(id=self.user_id, email="test@example.com"),
        )
        self.replace(dependencies.session_service, "get_session_csrf", self.csrf)
        now = datetime.now(UTC)
        result = JobRead(
            id=self.job_id,
            workspace_id=self.workspace_id,
            document_version_id=uuid4(),
            type="parse_document",
            status="queued",
            attempt=2,
            progress=0,
            error_code=None,
            created_at=now,
            updated_at=now,
        )
        self.retry = self.replace(jobs.job_service, "retry_parse_job", result)

    def replace(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def test_success(self):
        response = self.client.post(self.url, headers={"X-CSRF-Token": self.csrf})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "queued")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.retry.assert_called_once_with(
            self.session, workspace_id=self.workspace_id, job_id=self.job_id, user_id=self.user_id
        )

    def test_version_lookup_is_get_without_csrf(self):
        version_id = uuid4()
        url = f"/api/v1/workspaces/{self.workspace_id}/jobs/by-version/{version_id}"
        with patch.object(
            jobs.job_service, "get_parse_job_for_version", return_value=self.retry.return_value
        ) as lookup:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "no-store")
            lookup.assert_called_once_with(
                self.session, workspace_id=self.workspace_id, version_id=version_id, user_id=self.user_id
            )

    def test_version_lookup_requires_login(self):
        self.auth.side_effect = LoginRequiredError("expired")
        with patch.object(jobs.job_service, "get_parse_job_for_version") as lookup:
            response = self.client.get(f"/api/v1/workspaces/{self.workspace_id}/jobs/by-version/{uuid4()}")
            self.assertEqual(response.status_code, 401)
            lookup.assert_not_called()

    def test_login_required(self):
        self.auth.side_effect = LoginRequiredError("expired")
        self.assertEqual(self.client.post(self.url).status_code, 401)
        self.retry.assert_not_called()

    def test_missing_or_wrong_csrf(self):
        for token in ("", "short", "b" * 43):
            self.assertEqual(self.client.post(self.url, headers={"X-CSRF-Token": token}).status_code, 403)
        self.retry.assert_not_called()

    def test_untrusted_origin(self):
        response = self.client.post(
            self.url, headers={"X-CSRF-Token": self.csrf, "Origin": "https://untrusted.invalid"}
        )
        self.assertEqual(response.status_code, 403)
        self.retry.assert_not_called()

    def test_permission_and_conflict(self):
        for error, status in ((WorkspacePermissionError("denied"), 403), (JobRetryConflictError("changed"), 409)):
            self.retry.side_effect = error
            response = self.client.post(self.url, headers={"X-CSRF-Token": self.csrf})
            self.assertEqual(response.status_code, status)
            if status == 409:
                self.assertEqual(response.headers["cache-control"], "no-store")


if __name__ == "__main__":
    unittest.main(verbosity=2)
