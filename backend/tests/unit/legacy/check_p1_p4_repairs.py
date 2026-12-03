"""限流、任务补投和失败收尾回归，不发送邮件或云端请求。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch
from uuid import uuid4

from fastapi import HTTPException
from redis.exceptions import RedisError
from starlette.requests import Request

from app.common.web import dependencies
from app.modules.auth.repositories import passwords
from app.modules.knowledge import tasks
from app.modules.knowledge.services import processing


class RepairTests(unittest.TestCase):
    def request(self, method="POST", address="192.0.2.1"):
        return Request({"type": "http", "method": method, "client": (address, 1234), "headers": []})

    def test_auth_rate_limit_and_retry_after(self):
        client = MagicMock()
        pipeline = client.pipeline.return_value.__enter__.return_value
        pipeline.execute.return_value = [3, False, 12]
        settings = SimpleNamespace(auth_ip_rate_limit=2, auth_ip_rate_window_seconds=60)
        with patch.object(dependencies, "get_settings", return_value=settings):
            with self.assertRaises(HTTPException) as caught:
                dependencies.require_auth_rate_limit(self.request(), client)
        self.assertEqual(caught.exception.status_code, 429)
        self.assertEqual(caught.exception.headers["Retry-After"], "12")
        client.pipeline.assert_called_once_with(transaction=True)
        self.assertEqual(pipeline.expire.call_args.kwargs, {"nx": True})

    def test_rate_limit_skips_reads_and_fails_closed(self):
        client = MagicMock()
        dependencies.require_auth_rate_limit(self.request("GET"), client)
        client.pipeline.assert_not_called()
        client.pipeline.side_effect = RedisError("unavailable")
        with self.assertRaises(HTTPException) as caught:
            dependencies.require_auth_rate_limit(self.request(), client)
        self.assertEqual(caught.exception.status_code, 503)

    def test_password_failure_uses_supplied_ttl(self):
        client = Mock()
        client.eval.return_value = 1
        with patch.object(passwords, "get_settings", side_effect=AssertionError("不读取设置密码的 TTL")):
            self.assertEqual(passwords.record_password_failure(client, "test@example.com", ttl_seconds=73), 1)
        self.assertEqual(client.eval.call_args.args[-1], 73)

    def test_redispatch_schedule_and_runtime_switch(self):
        settings = tasks.get_settings()
        if settings.parse_redispatch_enabled:
            entry = tasks.celery_app.conf.beat_schedule["redispatch-queued-parse-jobs"]
            self.assertEqual(entry["task"], "knowledge.redispatch_parse_jobs")
        self.assertEqual(
            tasks.celery_app.conf.task_routes["knowledge.redispatch_parse_jobs"]["queue"],
            settings.celery_queue_name + ".maintenance",
        )
        with patch.object(tasks, "get_settings", return_value=SimpleNamespace(parse_redispatch_enabled=False)):
            with patch.object(tasks, "redispatch_document_jobs") as send:
                tasks.redispatch_parse_jobs_task.run()
                send.assert_not_called()

    def test_input_error_marks_failure_without_hiding_original_error(self):
        with (
            patch.object(processing, "start_parse_job", return_value=2),
            patch.object(processing, "get_parse_job_input", side_effect=RuntimeError("输入不一致")),
            patch.object(processing, "fail_parse_job", side_effect=RuntimeError("数据库暂不可用")) as fail,
            patch.object(processing, "logger"),
        ):
            with self.assertRaisesRegex(RuntimeError, "输入不一致"):
                processing.run_parse_job(Mock(), workspace_id=uuid4(), job_id=uuid4())
            self.assertEqual(fail.call_args.kwargs["attempt"], 2)
            self.assertEqual(fail.call_args.kwargs["error_code"], "parse_execution_failed")


if __name__ == "__main__":
    unittest.main()
