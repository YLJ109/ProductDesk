"""到期报告离线检查，不接业务数据库。"""

import unittest
from datetime import UTC, datetime
from unittest.mock import MagicMock

from scripts.report_retention import collect_report


class RetentionTests(unittest.TestCase):
    """窗口、只读事务、NULL 和输出边界检查。"""

    def setUp(self):
        self.session = MagicMock()
        self.session.execute.return_value.one.return_value = (3, 1, None)
        self.now = datetime(2026, 12, 2, tzinfo=UTC)

    def test_report_and_read_only(self):
        report = collect_report(self.session, now=self.now, usage_days=90, audit_days=365)
        self.assertEqual(report["mode"], "report_only")
        self.assertEqual(report["tables"]["model_call_usage"]["candidate_records"], 1)
        calls = self.session.execute.call_args_list
        self.assertIn("READ ONLY", str(calls[0].args[0]))
        self.assertIn("statement_timeout", str(calls[1].args[0]))
        self.assertIn("created_at <", str(calls[2].args[0]))
        self.assertEqual(set(report["tables"]), {"model_call_usage", "platform_audit_logs"})
        self.session.commit.assert_not_called()
        self.session.delete.assert_not_called()

    def test_empty(self):
        self.session.execute.return_value.one.return_value = (0, 0, None)
        report = collect_report(self.session, now=self.now, usage_days=90, audit_days=365)
        for row in report["tables"].values():
            self.assertEqual(row["candidate_records"], 0)
            self.assertIsNone(row["oldest_record_at"])

    def test_invalid_policy(self):
        for days in (0, -1, 3651, True):
            with self.assertRaises(ValueError):
                collect_report(self.session, now=self.now, usage_days=days, audit_days=365)
        self.session.execute.assert_not_called()

    def test_naive_time(self):
        with self.assertRaises(ValueError):
            collect_report(self.session, now=self.now.replace(tzinfo=None), usage_days=90, audit_days=365)
        self.session.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
