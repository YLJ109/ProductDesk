"""心跳业务事务验证，不连接数据库。"""

import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge import tasks
from app.modules.knowledge.services import processing


class ParseHeartbeatTests(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.args = {"workspace_id": uuid4(), "job_id": uuid4(), "attempt": 2}

    def test_result_and_default_progress(self):
        for updated in (True, False):
            with patch.object(processing.job_repository, "heartbeat_parse_job", return_value=updated) as heartbeat:
                self.assertIs(processing.refresh_parse_job_heartbeat(self.session, **self.args), updated)
                heartbeat.assert_called_once_with(self.session, **self.args, progress=0)

    def test_explicit_progress(self):
        with patch.object(processing.job_repository, "heartbeat_parse_job", return_value=True) as heartbeat:
            processing.refresh_parse_job_heartbeat(self.session, **self.args, progress=40)
            heartbeat.assert_called_once_with(self.session, **self.args, progress=40)

    def test_repository_error_propagates_to_transaction(self):
        error = RuntimeError("database unavailable")
        with patch.object(processing.job_repository, "heartbeat_parse_job", side_effect=error):
            with self.assertRaises(RuntimeError) as caught:
                processing.refresh_parse_job_heartbeat(self.session, **self.args)
        self.assertIs(caught.exception, error)
        self.assertIs(self.session.begin.return_value.__exit__.call_args.args[1], error)

    def test_commit_failure_is_not_reported_as_success(self):
        self.session.begin.return_value.__exit__.side_effect = RuntimeError("commit failed")
        with patch.object(processing.job_repository, "heartbeat_parse_job", return_value=True):
            with self.assertRaisesRegex(RuntimeError, "commit failed"):
                processing.refresh_parse_job_heartbeat(self.session, **self.args)

    def test_worker_heartbeat_closes_independent_session(self):
        with patch.object(tasks, "SessionLocal") as factory:
            with patch.object(tasks, "refresh_parse_job_heartbeat", return_value=True) as heartbeat:
                self.assertTrue(tasks.send_parse_job_heartbeat(**self.args))
                heartbeat.assert_called_once_with(factory.return_value.__enter__.return_value, **self.args)
                factory.return_value.__exit__.assert_called_once_with(None, None, None)

    def test_worker_heartbeat_closes_on_database_failure(self):
        with patch.object(tasks, "SessionLocal") as factory:
            with patch.object(tasks, "refresh_parse_job_heartbeat", side_effect=RuntimeError("database failure")):
                with self.assertRaises(RuntimeError):
                    tasks.send_parse_job_heartbeat(**self.args)
                factory.return_value.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
