"""MinerU 轮询验证：虚拟时间和 SDK 响应，不联网、不真实等待。"""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.modules.rag import mineru_client
from app.modules.rag.exceptions import DocumentParseError


class MineruPollingTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.client = Mock()
        self.done = SimpleNamespace(state="done", markdown="正文")
        settings = SimpleNamespace(mineru_max_wait_seconds=12, mineru_poll_interval_seconds=5)
        for replacement in (
            patch.object(mineru_client, "get_settings", return_value=settings),
            patch.object(mineru_client, "monotonic", side_effect=lambda: self.now),
            patch.object(mineru_client, "sleep", side_effect=self.advance),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)

    def advance(self, seconds):
        self.now += seconds

    def test_waits_empty_and_pending_then_done(self):
        self.client.get_batch.side_effect = [[], [SimpleNamespace(state="running")], [self.done]]
        heartbeat = Mock(return_value=True)
        result = mineru_client.wait_for_parse_result(self.client, "batch", heartbeat=heartbeat)
        self.assertIs(result, self.done)
        self.assertEqual(self.now, 10)
        self.assertEqual(heartbeat.call_count, 4)
        self.client.get_batch.assert_called_with("batch")

    def test_timeout_and_short_final_sleep(self):
        self.client.get_batch.return_value = []
        with self.assertRaisesRegex(DocumentParseError, "超时"):
            mineru_client.wait_for_parse_result(self.client, "batch")
        self.assertEqual(self.now, 12)
        self.assertEqual(self.client.get_batch.call_count, 3)

    def test_late_result_is_rejected(self):
        def late(batch):
            self.now = 13
            return [self.done]

        self.client.get_batch.side_effect = late
        with self.assertRaisesRegex(DocumentParseError, "超时"):
            mineru_client.wait_for_parse_result(self.client, "batch")

    def test_failed_or_multiple_results(self):
        for results in ([SimpleNamespace(state="failed")], [self.done, self.done]):
            self.client.get_batch.return_value = results
            with self.assertRaises(DocumentParseError):
                mineru_client.wait_for_parse_result(self.client, "batch")

    def test_lost_heartbeat_before_request(self):
        with self.assertRaisesRegex(DocumentParseError, "执行权"):
            mineru_client.wait_for_parse_result(self.client, "batch", heartbeat=lambda: False)
        self.client.get_batch.assert_not_called()

    def test_lost_heartbeat_after_result(self):
        self.client.get_batch.return_value = [self.done]
        with self.assertRaisesRegex(DocumentParseError, "执行权"):
            mineru_client.wait_for_parse_result(self.client, "batch", heartbeat=Mock(side_effect=[True, False]))

    def test_database_error_propagates(self):
        with self.assertRaises(RuntimeError):
            mineru_client.wait_for_parse_result(self.client, "batch", heartbeat=Mock(side_effect=RuntimeError("db")))
        self.client.get_batch.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
