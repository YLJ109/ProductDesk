"""定时扫描配置和入口验证，不启动 Beat、不连接队列或数据库。"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.jobs import beat, worker
from app.modules.knowledge import tasks


class ExpiryScheduleTests(unittest.TestCase):
    def test_schedule_routes_to_maintenance_queue(self):
        settings = tasks.get_settings()
        entry = tasks.celery_app.conf.beat_schedule.get("expire-stale-parse-jobs")
        if settings.parse_expiry_enabled:
            self.assertEqual(entry["task"], "knowledge.expire_parse_jobs")
            self.assertEqual(entry["schedule"], settings.parse_expiry_interval_seconds)
            self.assertEqual(entry["options"]["expires"], settings.parse_expiry_interval_seconds)
        else:
            self.assertIsNone(entry)
        route = tasks.celery_app.conf.task_routes["knowledge.expire_parse_jobs"]
        self.assertEqual(route["queue"], settings.celery_queue_name + ".maintenance")
        self.assertIn("knowledge.expire_parse_jobs", tasks.celery_app.tasks)

    def test_task_uses_config(self):
        settings = SimpleNamespace(
            parse_expiry_enabled=True,
            parse_heartbeat_timeout_seconds=1800,
            parse_expiry_batch_size=50,
            index_job_timeout_seconds=3600,
        )
        with patch.object(tasks, "get_settings", return_value=settings):
            with patch.object(tasks, "expire_document_jobs", return_value=(3, 2, 1, 0)) as scan:
                tasks.expire_parse_jobs_task.run()
                self.assertEqual(scan.call_count, 2)
                self.assertEqual(scan.call_args_list[0].kwargs, {"timeout_seconds": 1800, "limit": 50})
                self.assertEqual(
                    scan.call_args_list[1].kwargs, {"timeout_seconds": 3600, "limit": 50, "job_type": "index_document"}
                )

    def test_disabled_task_does_nothing(self):
        with patch.object(tasks, "get_settings", return_value=SimpleNamespace(parse_expiry_enabled=False)):
            with patch.object(tasks, "expire_document_jobs") as scan:
                tasks.expire_parse_jobs_task.run()
                scan.assert_not_called()

    def test_partial_failure_is_visible(self):
        settings = SimpleNamespace(
            parse_expiry_enabled=True,
            parse_heartbeat_timeout_seconds=1800,
            parse_expiry_batch_size=100,
            index_job_timeout_seconds=3600,
        )
        with patch.object(tasks, "get_settings", return_value=settings):
            with patch.object(tasks, "expire_document_jobs", return_value=(3, 1, 1, 1)):
                with self.assertRaises(RuntimeError):
                    tasks.expire_parse_jobs_task.run()

    def test_workers_consume_separate_queues(self):
        for maintenance in (False, True):
            with patch.object(
                worker.argparse.ArgumentParser, "parse_args", return_value=SimpleNamespace(maintenance=maintenance)
            ):
                with patch.object(worker.celery_app, "worker_main") as start:
                    worker.main()
                    queue = worker.get_settings().celery_queue_name + (".maintenance" if maintenance else "")
                    self.assertIn("--queues=" + queue, start.call_args.args[0])

    def test_beat_uses_persistent_local_schedule(self):
        with patch.object(beat, "configure_logging"), patch.object(beat, "resolve_project_path") as path:
            with patch.object(beat.celery_app, "Beat") as scheduler:
                beat.main()
                path.return_value.mkdir.assert_called_once_with(parents=True, exist_ok=True)
                scheduler.return_value.run.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
