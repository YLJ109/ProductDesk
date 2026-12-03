"""超时扫描编排验证：模拟会话，不操作业务数据库。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.jobs import maintenance as scanner


class ExpiryScanTests(unittest.TestCase):
    def setUp(self):
        self.jobs = [SimpleNamespace(workspace_id=uuid4(), id=uuid4(), attempt=i + 1) for i in range(3)]

    def test_dry_run_never_updates(self):
        with patch.object(scanner, "SessionLocal") as factory:
            with patch.object(scanner, "list_stale_parse_jobs", return_value=self.jobs):
                with patch.object(scanner, "expire_parse_job") as expire:
                    self.assertEqual(scanner.expire_parse_jobs(dry_run=True), (3, 0, 0, 0))
                    expire.assert_not_called()
                    self.assertEqual(factory.call_count, 1)

    def test_failure_continues_and_each_job_has_own_session(self):
        sessions = [MagicMock() for _ in range(4)]
        with patch.object(scanner, "SessionLocal", side_effect=sessions):
            with patch.object(scanner, "list_stale_parse_jobs", return_value=self.jobs):
                with patch.object(scanner, "expire_parse_job", side_effect=[True, False, RuntimeError("db")]) as expire:
                    with self.assertLogs(scanner.logger, level="ERROR"):
                        self.assertEqual(scanner.expire_parse_jobs(), (3, 1, 1, 1))
                    self.assertEqual(expire.call_count, 3)
                    cutoffs = [call.kwargs["cutoff"] for call in expire.call_args_list]
                    self.assertEqual(len(set(cutoffs)), 1)
                    for index, call in enumerate(expire.call_args_list):
                        self.assertIs(call.args[0], sessions[index + 1].__enter__.return_value)
                        self.assertEqual(call.kwargs["attempt"], index + 1)
                    for session in sessions:
                        session.__exit__.assert_called_once()

    def test_invalid_arguments_do_not_open_session(self):
        with patch.object(scanner, "SessionLocal") as factory:
            for args in ({"timeout_seconds": 599}, {"timeout_seconds": 604801}, {"limit": 0}, {"limit": 501}):
                with self.assertRaises(ValueError):
                    scanner.expire_parse_jobs(**args)
            factory.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
