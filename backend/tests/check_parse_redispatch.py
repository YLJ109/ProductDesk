"""补投脚本验证，不连接数据库或消息队列。"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.jobs import maintenance as script


class RedispatchTests(unittest.TestCase):
    def setUp(self):
        self.jobs = [SimpleNamespace(workspace_id=uuid4(), id=uuid4()) for _ in range(2)]

    def test_send_after_session_closed(self):
        events = []
        with (
            patch.object(script, "SessionLocal") as factory,
            patch.object(script, "list_queued_parse_jobs", return_value=self.jobs),
        ):
            factory.return_value.__exit__.side_effect = lambda *args: events.append("closed")
            with patch("app.modules.knowledge.dispatch.enqueue_parse_job") as enqueue:
                enqueue.side_effect = lambda **kwargs: self.assertGreaterEqual(events.count("closed"), 2)
                self.assertEqual(script.redispatch_parse_jobs(), (2, 2, 0))
                self.assertEqual(
                    enqueue.call_args_list[0].kwargs,
                    {"workspace_id": self.jobs[0].workspace_id, "job_id": self.jobs[0].id},
                )

    def test_dry_run_never_sends(self):
        with (
            patch.object(script, "SessionLocal"),
            patch.object(script, "list_queued_parse_jobs", return_value=self.jobs),
            patch("app.modules.knowledge.dispatch.enqueue_parse_job") as enqueue,
        ):
            self.assertEqual(script.redispatch_parse_jobs(dry_run=True), (2, 0, 0))
            enqueue.assert_not_called()

    def test_failure_does_not_stop_later_candidates(self):
        with (
            patch.object(script, "SessionLocal"),
            patch.object(script, "list_queued_parse_jobs", return_value=self.jobs),
            patch.object(script, "logger"),
            patch(
                "app.modules.knowledge.dispatch.enqueue_parse_job", side_effect=[ConnectionError("模拟队列故障"), None]
            ),
        ):
            self.assertEqual(script.redispatch_parse_jobs(), (2, 1, 1))

    def test_invalid_parameters_do_not_open_database(self):
        with patch.object(script, "SessionLocal") as factory:
            for kwargs in ({"limit": 0}, {"limit": 501}, {"min_age_seconds": 0}, {"min_age_seconds": 604801}):
                with self.assertRaises(ValueError):
                    script.redispatch_parse_jobs(**kwargs)
            factory.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
