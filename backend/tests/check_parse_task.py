"""任务入口验证：模拟数据库会话，不连接消息队列或云服务。"""

import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge import tasks


class ParseTaskTests(unittest.TestCase):
    def setUp(self):
        self.workspace_id, self.job_id = uuid4(), uuid4()
        self.session = MagicMock()

    def test_distinct_ids_are_converted_correctly(self):
        with (
            patch.object(tasks, "SessionLocal") as factory,
            patch.object(tasks, "run_parse_job", return_value=True) as run,
        ):
            factory.return_value.__enter__.return_value = self.session
            tasks.parse_document_task.run(str(self.workspace_id), str(self.job_id))
            run.assert_called_once()
            self.assertEqual(run.call_args.args, (self.session,))
            self.assertEqual(run.call_args.kwargs["workspace_id"], self.workspace_id)
            self.assertEqual(run.call_args.kwargs["job_id"], self.job_id)
            heartbeat = run.call_args.kwargs["heartbeat"]
            with patch.object(tasks, "send_parse_job_heartbeat", return_value=True) as send:
                self.assertTrue(heartbeat(7))
                send.assert_called_once_with(self.workspace_id, self.job_id, 7)
            factory.return_value.__exit__.assert_called_once_with(None, None, None)

    def test_invalid_ids_never_reach_business_function(self):
        for workspace_id, job_id in (("invalid", str(self.job_id)), (str(self.workspace_id), "invalid")):
            with self.subTest(workspace_id=workspace_id, job_id=job_id):
                with patch.object(tasks, "SessionLocal") as factory, patch.object(tasks, "run_parse_job") as run:
                    with self.assertRaises(ValueError):
                        tasks.parse_document_task.run(workspace_id, job_id)
                    run.assert_not_called()
                    factory.assert_not_called()

    def test_business_exception_propagates_and_closes_session(self):
        error = RuntimeError("模拟解析任务失败")
        with patch.object(tasks, "SessionLocal") as factory, patch.object(tasks, "run_parse_job", side_effect=error):
            with self.assertRaises(RuntimeError) as caught:
                tasks.parse_document_task.run(str(self.workspace_id), str(self.job_id))
            self.assertIs(caught.exception, error)
            factory.return_value.__exit__.assert_called_once()

    def test_task_registration(self):
        self.assertEqual(tasks.parse_document_task.name, "knowledge.parse_document")
        self.assertIn("knowledge.parse_document", tasks.celery_app.tasks)


if __name__ == "__main__":
    unittest.main(verbosity=2)
