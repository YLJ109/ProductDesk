"""按空间用量汇总契约检查，不访问真实数据库。"""

import inspect
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.conversations import repository, service
from app.modules.workspaces.exceptions import WorkspacePermissionError


class UsageQueryTests(unittest.TestCase):
    """权限先于查询，时间窗口与字段覆盖范围明确。"""

    def setUp(self):
        self.session = MagicMock()
        self.scope = dict(workspace_id=uuid4(), user_id=uuid4())
        self.end = datetime.now(UTC)
        self.start = self.end - timedelta(days=7)
        self.authorize = patch.object(service, "require_workspace_manager", return_value=SimpleNamespace(role="admin"))
        self.guard = self.authorize.start()
        self.addCleanup(self.authorize.stop)

    def test_unknown_usage(self):
        row = dict(
            provider="test",
            model="offline",
            calls=2,
            failed_calls=1,
            stopped_calls=0,
            known_usage_calls=0,
            reported_total_tokens=None,
            total_duration_ms=30,
        )
        with patch.object(repository, "summarize_model_usage", return_value=[row]):
            result = service.get_workspace_usage(self.session, **self.scope, start_at=self.start, end_at=self.end)
        self.assertIsNone(result.groups[0].reported_total_tokens)
        self.assertEqual(result.groups[0].calls, 2)
        self.guard.assert_called_once_with(self.session, **self.scope)

    def test_permission_before_query(self):
        self.guard.side_effect = WorkspacePermissionError("需要管理员权限")
        with patch.object(repository, "summarize_model_usage") as query, self.assertRaises(WorkspacePermissionError):
            service.get_workspace_usage(self.session, **self.scope, start_at=self.start, end_at=self.end)
        query.assert_not_called()

    def test_time_limits(self):
        for start, end in (
            (self.end, self.start),
            (self.end - timedelta(days=32), self.end),
            (self.start.replace(tzinfo=None), self.end),
        ):
            with self.assertRaises(ValueError):
                service.get_workspace_usage(self.session, **self.scope, start_at=start, end_at=end)

    def test_scoped_sql(self):
        self.session.execute.return_value.mappings.return_value.all.return_value = []
        repository.summarize_model_usage(
            self.session, workspace_id=self.scope["workspace_id"], start_at=self.start, end_at=self.end
        )
        statement = self.session.execute.call_args.args[0]
        sql = str(statement)
        self.assertIn("workspace_id =", sql)
        self.assertIn("created_at >=", sql)
        self.assertIn("created_at <", sql)
        self.assertIn(self.scope["workspace_id"], statement.compile().params.values())
        self.assertNotIn("coalesce", sql.lower())

    def test_empty(self):
        with patch.object(repository, "summarize_model_usage", return_value=[]):
            result = service.get_workspace_usage(self.session, **self.scope, start_at=self.start, end_at=self.end)
        self.assertEqual(result.groups, [])
        self.assertEqual(result.workspace_id, self.scope["workspace_id"])


if __name__ == "__main__":
    if (
        not hasattr(service, "get_workspace_usage")
        or "start_at" not in inspect.signature(service.get_workspace_usage).parameters
    ):
        raise SystemExit("待保存：按空间用量查询接口尚未接入，未执行功能验收。")
    unittest.main()
