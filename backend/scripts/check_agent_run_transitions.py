"""P7 状态转换模拟检查，不连接数据库或模型。"""

import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from scripts.check_agent_run_service import RunServiceTests


class TransitionTests(RunServiceTests):
    def setUp(self):
        super().setUp()
        self.run.status = "running"
        self.draft = SimpleNamespace(
            id=uuid4(), version=3, status="pending", expires_at=datetime.now(UTC) + timedelta(hours=1)
        )
        self.session.scalar.return_value = self.draft

    def wait(self):
        return self.service.mark_waiting(self.session, run_id=self.run.id, draft_id=self.draft.id, **self.scope)

    def finish(self, status="completed"):
        return self.service.finish_run(self.session, run_id=self.run.id, status=status, **self.scope)

    def test_wait_captures_database_version_and_deadline(self):
        result = self.wait()
        self.assertEqual((result.status, result.ticket_draft_id, result.draft_version), ("waiting", self.draft.id, 3))
        self.assertEqual(result.expires_at, self.draft.expires_at)
        self.assertTrue(self.lookup.call_args.kwargs["for_update"])
        statement = self.session.scalar.call_args.args[0]
        from sqlalchemy.dialects import postgresql

        query = statement.compile(dialect=postgresql.dialect())
        self.assertIn("FOR UPDATE", str(query))
        for value in (
            self.draft.id,
            self.scope["workspace_id"],
            self.scope["knowledge_base_id"],
            self.scope["user_id"],
        ):
            self.assertIn(value, query.params.values())

    def test_wait_preserves_shorter_deadline(self):
        deadline = datetime.now(UTC) + timedelta(minutes=2)
        self.run.expires_at = deadline
        self.assertEqual(self.wait().expires_at, deadline)

    def test_invalid_draft_does_not_change_run(self):
        for value in (
            None,
            SimpleNamespace(status="confirmed"),
            SimpleNamespace(status="pending", expires_at=datetime.now(UTC) - timedelta(seconds=1)),
        ):
            self.session.scalar.return_value = value
            with self.subTest(draft=value), self.assertRaises(self.errors.AgentRunConflictError):
                self.wait()
            self.assertEqual(self.run.status, "running")

    def test_finish_is_repeatable_and_cannot_overwrite(self):
        self.assertEqual(self.finish().status, "completed")
        self.assertEqual(self.finish().status, "completed")
        self.assertEqual(self.session.flush.call_count, 1)
        with self.assertRaises(self.errors.AgentRunConflictError):
            self.finish("failed")

    def test_failure_stores_only_safe_code(self):
        self.assertEqual(self.finish("failed").error_code, "execution_failed")

    def test_waiting_and_cancelled_reject_late_completion(self):
        for status in ("pending", "waiting", "cancelled", "expired"):
            self.run.status = status
            with self.subTest(status=status), self.assertRaises(self.errors.AgentRunConflictError):
                self.finish()
            self.assertEqual(self.run.status, status)

    def test_expired_running_rejects_both_operations(self):
        self.run.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        for operation in (self.wait, self.finish):
            with self.assertRaises(self.errors.AgentRunConflictError):
                operation()
        self.assertEqual(self.run.status, "running")


def main():
    from app.modules.agent import run_service

    if not all(hasattr(run_service, name) for name in ("mark_waiting", "finish_run")):
        raise SystemExit("请先保存 mark_waiting、finish_run 及三个导入；当前未验证状态转换。")
    names = [name for name in TransitionTests.__dict__ if name.startswith("test_")]
    suite = unittest.TestSuite(TransitionTests(name) for name in names)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("通过：7 项状态转换模拟检查；未验证真实并发、草稿恢复或建单。")


if __name__ == "__main__":
    main()
