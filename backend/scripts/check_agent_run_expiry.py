"""过期活动执行收尾模拟检查，不连接数据库。"""

import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.modules.agent import run_service


class ExpiryTests(unittest.TestCase):
    """验证过期边界与不修改草稿的行为。"""

    def check_record(self, record):
        session = MagicMock()
        with patch.object(run_service.repository, "get_active_run", return_value=record):
            result = run_service._expire_active_run(session, conversation_id="test")
        return result, session

    def test_missing_does_not_write(self):
        result, session = self.check_record(None)
        self.assertFalse(result)
        session.flush.assert_not_called()

    def test_unexpired_and_unbounded_do_not_write(self):
        for deadline in (None, datetime.now(UTC) + timedelta(hours=1)):
            record = SimpleNamespace(status="waiting", expires_at=deadline)
            result, session = self.check_record(record)
            self.assertFalse(result)
            self.assertEqual(record.status, "waiting")
            session.flush.assert_not_called()

    def test_all_active_states_expire_without_touching_binding(self):
        for status in ("pending", "running", "waiting"):
            record = SimpleNamespace(
                status=status,
                expires_at=datetime.now(UTC) - timedelta(seconds=1),
                ticket_draft_id="draft",
                draft_version=3,
            )
            result, session = self.check_record(record)
            self.assertTrue(result)
            self.assertEqual((record.status, record.error_code), ("expired", "execution_expired"))
            self.assertEqual((record.ticket_draft_id, record.draft_version), ("draft", 3))
            session.flush.assert_called_once()
            session.commit.assert_not_called()


if __name__ == "__main__":
    if not hasattr(run_service, "_expire_active_run"):
        raise SystemExit("请先保存 _expire_active_run 及两处接线；本脚本未验证数据库并发。")
    unittest.main(verbosity=2)
