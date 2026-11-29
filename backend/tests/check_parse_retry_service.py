"""重试业务验证：模拟仓储和队列，不操作真实服务。"""

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge.exceptions import JobNotFoundError, JobRetryConflictError
from app.modules.knowledge.services import job as service
from app.modules.workspaces.exceptions import WorkspacePermissionError


class ParseRetryTests(unittest.TestCase):
    def setUp(self):
        self.args = dict(workspace_id=uuid4(), job_id=uuid4(), user_id=uuid4())
        self.session = MagicMock()
        self.inside = False
        self.session.begin.return_value.__enter__.side_effect = lambda: setattr(self, "inside", True)
        self.session.begin.return_value.__exit__.side_effect = lambda *args: setattr(self, "inside", False)
        now = datetime.now(UTC)
        self.job = SimpleNamespace(
            id=self.args["job_id"],
            workspace_id=self.args["workspace_id"],
            document_version_id=uuid4(),
            type="parse_document",
            status="failed",
            attempt=2,
            progress=30,
            error_code="parse_timeout",
            created_at=now,
            updated_at=now,
        )
        self.manager = self.replace(service, "require_workspace_manager", None)
        self.get_job = self.replace(service.job_repository, "get_job_by_id", self.job)
        self.base = self.replace(service.job_repository, "get_job_knowledge_base", object())
        self.requeue = self.replace(service.job_repository, "requeue_failed_parse_job", True)
        self.reset = self.replace(service.document_repository, "reset_failed_document_parse", True)
        self.send = self.replace(service, "enqueue_parse_job", None)
        self.session.refresh.side_effect = self.refresh
        self.send.side_effect = self.dispatch

    def replace(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def refresh(self, job):
        job.status, job.progress, job.error_code = "queued", 0, None

    def dispatch(self, **kwargs):
        self.assertFalse(self.inside, "入队必须发生在事务结束后")

    def retry(self):
        return service.retry_parse_job(self.session, **self.args)

    def test_success(self):
        result = self.retry()
        self.assertEqual((result.status, result.attempt), ("queued", 2))
        self.requeue.assert_called_once_with(
            self.session, workspace_id=self.args["workspace_id"], job_id=self.args["job_id"], attempt=2
        )
        self.reset.assert_called_once_with(
            self.session, workspace_id=self.args["workspace_id"], version_id=self.job.document_version_id
        )
        self.send.assert_called_once_with(workspace_id=self.args["workspace_id"], job_id=self.args["job_id"])

    def test_permission_denied(self):
        self.manager.side_effect = WorkspacePermissionError("denied")
        with self.assertRaises(WorkspacePermissionError):
            self.retry()
        self.requeue.assert_not_called()
        self.send.assert_not_called()

    def test_missing_or_inaccessible(self):
        for job, base in ((None, object()), (self.job, None)):
            self.get_job.return_value, self.base.return_value = job, base
            with self.assertRaises(JobNotFoundError):
                self.retry()
        self.requeue.assert_not_called()
        self.send.assert_not_called()

    def test_wrong_status_or_type(self):
        for status, kind in (
            ("running", "parse_document"),
            ("queued", "parse_document"),
            ("succeeded", "parse_document"),
            ("failed", "other"),
        ):
            self.job.status, self.job.type = status, kind
            with self.assertRaises(JobRetryConflictError):
                self.retry()
        self.send.assert_not_called()

    def test_requeue_conflict(self):
        self.requeue.return_value = False
        with self.assertRaises(JobRetryConflictError):
            self.retry()
        self.reset.assert_not_called()
        self.send.assert_not_called()

    def test_version_conflict_rolls_back(self):
        self.reset.return_value = False
        with self.assertRaises(JobRetryConflictError):
            self.retry()
        self.assertIs(self.session.begin.return_value.__exit__.call_args.args[0], JobRetryConflictError)
        self.send.assert_not_called()

    def test_commit_failure_does_not_send(self):
        self.session.begin.return_value.__exit__.side_effect = RuntimeError("commit failure")
        with self.assertRaises(RuntimeError):
            self.retry()
        self.send.assert_not_called()

    def test_queue_failure_keeps_success_response(self):
        self.send.side_effect = RuntimeError("queue unavailable")
        with self.assertLogs(service.logger, level="ERROR"):
            result = self.retry()
        self.assertEqual(result.status, "queued")


if __name__ == "__main__":
    unittest.main(verbosity=2)
