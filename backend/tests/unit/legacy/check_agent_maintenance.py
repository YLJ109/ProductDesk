"""维护任务注册与调度模拟检查，不向 Redis 投递任务。"""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.jobs.celery_app import celery_app
from app.modules.agent import tasks


class MaintenanceTests(unittest.TestCase):
    """核对注册、队列、调度和关闭开关。"""

    def test_registration_and_queue(self):
        celery_app.loader.import_default_modules()
        self.assertIn("agent.expire_runs", celery_app.tasks)
        routed = celery_app.amqp.router.route({}, "agent.expire_runs")
        expected = tasks.get_settings().celery_queue_name + ".maintenance"
        self.assertEqual(routed["queue"].name, expected)

    def test_schedule_matches_settings(self):
        settings = tasks.get_settings()
        entry = celery_app.conf.beat_schedule.get("expire-agent-runs")
        if settings.agent_expiry_enabled:
            self.assertEqual(entry["task"], "agent.expire_runs")
            self.assertEqual(entry["schedule"], settings.agent_expiry_interval_seconds)
            self.assertEqual(entry["options"]["expires"], settings.agent_expiry_interval_seconds)
        else:
            self.assertIsNone(entry)

    def test_disabled_task_does_not_open_database(self):
        with patch.object(tasks, "get_settings", return_value=SimpleNamespace(agent_expiry_enabled=False)):
            with patch.object(tasks, "SessionLocal") as factory:
                tasks.expire_runs_task.run()
                factory.assert_not_called()

    def test_enabled_task_passes_batch_limit(self):
        settings = SimpleNamespace(agent_expiry_enabled=True, agent_expiry_batch_size=7)
        with patch.object(tasks, "get_settings", return_value=settings):
            with (
                patch.object(tasks, "SessionLocal") as factory,
                patch.object(tasks, "expire_runs", return_value=2) as scan,
            ):
                tasks.expire_runs_task.run()
                scan.assert_called_once_with(factory.return_value.__enter__.return_value, limit=7)


if __name__ == "__main__":
    unittest.main(verbosity=2)
