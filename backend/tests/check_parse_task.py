"""任务入口验证：模拟数据库会话，不连接消息队列或云服务。"""

import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge import tasks
from app.modules.knowledge.repositories import job as job_repository
from app.modules.knowledge.services import processing


class ParseTaskTests(unittest.TestCase):
    def setUp(self):
        self.workspace_id, self.job_id = uuid4(), uuid4()
        self.session = MagicMock()
        lookup = patch.object(job_repository, "get_queued_index_job_id", return_value=None, create=True)
        self.lookup = lookup.start()
        self.addCleanup(lookup.stop)
        sender = patch.object(tasks, "enqueue_index_job", create=True)
        self.sender = sender.start()
        self.addCleanup(sender.stop)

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

    def test_queued_index_is_sent_after_session_closes(self):
        index_id = uuid4()
        self.lookup.return_value = index_id
        for completed in (True, False):
            with (
                self.subTest(completed=completed),
                patch.object(tasks, "SessionLocal") as factory,
                patch.object(tasks, "run_parse_job", return_value=completed),
            ):
                factory.return_value.__enter__.return_value = self.session
                self.session.reset_mock()
                self.sender.reset_mock()

                def send(**kwargs):
                    self.session.begin.return_value.__exit__.assert_called_once()
                    factory.return_value.__exit__.assert_called_once()

                self.sender.side_effect = send
                tasks.parse_document_task.run(str(self.workspace_id), str(self.job_id))
                self.sender.assert_called_once_with(workspace_id=self.workspace_id, job_id=index_id)
                self.lookup.assert_called_with(self.session, workspace_id=self.workspace_id, parse_job_id=self.job_id)

    def test_no_queued_index_sends_nothing(self):
        with patch.object(tasks, "SessionLocal") as factory, patch.object(tasks, "run_parse_job", return_value=False):
            factory.return_value.__enter__.return_value = self.session
            tasks.parse_document_task.run(str(self.workspace_id), str(self.job_id))
            self.sender.assert_not_called()

    def test_broker_failure_propagates_after_session_closes(self):
        self.lookup.return_value = uuid4()
        self.sender.side_effect = RuntimeError("队列不可用")
        with patch.object(tasks, "SessionLocal") as factory, patch.object(tasks, "run_parse_job", return_value=True):
            factory.return_value.__enter__.return_value = self.session
            with self.assertRaisesRegex(RuntimeError, "队列不可用"):
                tasks.parse_document_task.run(str(self.workspace_id), str(self.job_id))
            factory.return_value.__exit__.assert_called_once_with(None, None, None)


class ParseCompletionTests(unittest.TestCase):
    def test_index_job_created_inside_completion_transaction(self):
        session, job = MagicMock(), MagicMock()
        workspace_id, job_id, version_id = uuid4(), uuid4(), uuid4()
        job.document_version_id = version_id
        with (
            patch.object(job_repository, "get_job_by_id", return_value=job),
            patch.object(job_repository, "succeed_parse_job", return_value=True) as finish,
            patch.object(processing.document_repository, "attach_parsed_content", return_value=True) as attach,
            patch.object(job_repository, "create_index_job") as create,
        ):

            def create_index(*args, **kwargs):
                session.begin.return_value.__enter__.assert_called_once()
                session.begin.return_value.__exit__.assert_not_called()

            create.side_effect = create_index
            self.assertTrue(
                processing.complete_parse_job(
                    session,
                    workspace_id=workspace_id,
                    job_id=job_id,
                    attempt=1,
                    object_key="parsed/test.json",
                    parser_version="text-v1",
                )
            )
            create.assert_called_once_with(session, workspace_id=workspace_id, document_version_id=version_id)

            create.reset_mock()
            finish.return_value = False
            self.assertFalse(
                processing.complete_parse_job(
                    session,
                    workspace_id=workspace_id,
                    job_id=job_id,
                    attempt=1,
                    object_key="parsed/test.json",
                    parser_version="text-v1",
                )
            )
            create.assert_not_called()
            finish.return_value = True
            attach.return_value = False
            with self.assertRaises(RuntimeError):
                processing.complete_parse_job(
                    session,
                    workspace_id=workspace_id,
                    job_id=job_id,
                    attempt=1,
                    object_key="parsed/test.json",
                    parser_version="text-v1",
                )
            create.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
