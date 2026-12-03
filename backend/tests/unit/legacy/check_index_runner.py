"""验证索引主流程，使用真实切分和模拟数据库、向量库，不调用模型。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge.services import processing as service
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


class IndexRunnerTests(unittest.TestCase):
    def setUp(self):
        self.workspace_id, self.job_id, self.version_id = [uuid4() for _ in range(3)]
        self.session, self.store = MagicMock(), MagicMock()
        self.store.col = None  # 首次入库走 add，已有集合的重试另测 upsert。
        self.source = service.IndexJobInput(
            version_id=self.version_id,
            document_id=uuid4(),
            knowledge_base_id=uuid4(),
            content_format="markdown",
            content=ParsedDocument(
                parser_version="test",
                blocks=[
                    ParsedBlock(
                        text="## 上传\n### 步骤\n选择文件并上传。\n### 注意\n等待完成。\n## 重试\n失败后重新提交。"
                    )
                ],
            ),
        )
        self.start = self.replace("start_index_job", return_value=2)
        self.load = self.replace("load_index_job_input", return_value=self.source)
        self.save = self.replace("save_index_parents", return_value=True)
        self.complete = self.replace("complete_index_job", return_value=True)
        self.fail = self.replace("fail_index_job", return_value=True)
        self.replace(
            "get_settings", return_value=SimpleNamespace(parent_chunk_size=3000, chunk_size=20, chunk_overlap=3)
        )
        self.events = []

        def save(*args, **kwargs):
            self.events.append("parents")
            return True

        def add(documents, ids, **kwargs):
            self.events.append("vectors")
            return ids

        def complete(*args, **kwargs):
            self.events.append("ready")
            return True

        self.save.side_effect = save
        self.store.add_documents.side_effect = add
        self.complete.side_effect = complete

    def replace(self, name, **kwargs):
        replacement = patch.object(service, name, **kwargs)
        mock = replacement.start()
        self.addCleanup(replacement.stop)
        return mock

    def run_job(self):
        return service.run_index_job(self.session, self.store, workspace_id=self.workspace_id, job_id=self.job_id)

    def test_success_preserves_parent_links_and_scope(self):
        self.assertTrue(self.run_job())
        self.assertEqual(self.events, ["parents", "vectors", "ready"])
        parents = self.save.call_args.kwargs["parents"]
        children = self.store.add_documents.call_args.kwargs["documents"]
        parent_map = {parent.metadata["parent_id"]: parent for parent in parents}
        for child in children:
            self.assertIn(child.page_content, parent_map[child.metadata["parent_id"]].page_content)
            for name, expected in (
                ("workspace_id", self.workspace_id),
                ("version_id", self.version_id),
                ("document_id", self.source.document_id),
                ("knowledge_base_id", self.source.knowledge_base_id),
            ):
                self.assertEqual(child.metadata[name], str(expected))
        self.complete.assert_called_once_with(
            self.session, workspace_id=self.workspace_id, job_id=self.job_id, attempt=2
        )
        self.fail.assert_not_called()

    def test_unclaimed_job_stops(self):
        self.start.return_value = None
        self.assertFalse(self.run_job())
        self.load.assert_not_called()
        self.store.add_documents.assert_not_called()

    def test_missing_input_stops(self):
        self.load.return_value = None
        self.assertFalse(self.run_job())
        self.save.assert_not_called()
        self.fail.assert_not_called()

    def test_parent_save_rejected_stops_before_vectors(self):
        self.save.side_effect = None
        self.save.return_value = False
        self.assertFalse(self.run_job())
        self.store.add_documents.assert_not_called()
        self.complete.assert_not_called()

    def test_input_failure_marks_failed(self):
        self.load.side_effect = RuntimeError("正文损坏")
        with self.assertRaisesRegex(RuntimeError, "正文损坏"):
            self.run_job()
        self.fail.assert_called_once_with(self.session, workspace_id=self.workspace_id, job_id=self.job_id, attempt=2)
        self.store.add_documents.assert_not_called()

    def test_parent_save_failure_stops_before_vectors(self):
        self.save.side_effect = RuntimeError("父正文写入失败")
        with self.assertRaisesRegex(RuntimeError, "父正文写入失败"):
            self.run_job()
        self.fail.assert_called_once()
        self.store.add_documents.assert_not_called()

    def test_vector_failure_does_not_complete(self):
        self.store.add_documents.side_effect = RuntimeError("向量写入失败")
        with self.assertRaisesRegex(RuntimeError, "向量写入失败"):
            self.run_job()
        self.fail.assert_called_once()
        self.complete.assert_not_called()

    def test_failure_cleanup_preserves_original_error(self):
        self.store.add_documents.side_effect = RuntimeError("向量写入失败")
        self.fail.side_effect = RuntimeError("数据库不可用")
        with self.assertLogs(service.logger, level="ERROR"):
            with self.assertRaisesRegex(RuntimeError, "向量写入失败"):
                self.run_job()

    def test_completion_rejected_returns_false(self):
        self.complete.side_effect = None
        self.complete.return_value = False
        self.assertFalse(self.run_job())
        self.fail.assert_not_called()

    def test_uncertain_final_commit_is_not_overwritten(self):
        self.complete.side_effect = RuntimeError("提交结果未知")
        with self.assertRaisesRegex(RuntimeError, "提交结果未知"):
            self.run_job()
        self.fail.assert_not_called()


class IndexCompletionTests(unittest.TestCase):
    def test_state_update_and_rejection(self):
        ids = {name: uuid4() for name in ("workspace_id", "job_id")}
        session = MagicMock()
        job = SimpleNamespace(
            id=ids["job_id"], document_version_id=uuid4(), status="running", progress=0, error_code=None
        )
        version = SimpleNamespace(id=job.document_version_id, document_id=uuid4(), status="embedding")
        document = SimpleNamespace(id=version.document_id, knowledge_base_id=uuid4())

        def publish(*args, **kwargs):
            self.assertEqual(kwargs["expected_status"], "embedding")
            self.assertEqual(job.status, "running")
            version.status = "published"
            return True

        with (
            patch.object(service.job_repository, "lock_running_index_job", return_value=job) as lock,
            patch.object(service.document_repository, "get_document_version", return_value=version) as read,
            patch.object(service.document_repository, "get_document_by_id", return_value=document),
            patch.object(service.document_repository, "publish_document_version", side_effect=publish) as publisher,
        ):
            self.assertTrue(service.complete_index_job(session, **ids, attempt=2))
            self.assertEqual((job.status, job.progress, version.status), ("succeeded", 100, "published"))
            publisher.assert_called_once_with(
                session,
                workspace_id=ids["workspace_id"],
                knowledge_base_id=document.knowledge_base_id,
                document_id=document.id,
                version_id=version.id,
                expected_status="embedding",
            )
            session.expire_all.assert_called_once()
            lock.assert_called_once_with(session, **ids, attempt=2)
            lock.return_value = None
            read.reset_mock()
            self.assertFalse(service.complete_index_job(session, **ids, attempt=1))
            read.assert_not_called()
            lock.return_value = job
            for value in (None, SimpleNamespace(status="published"), SimpleNamespace(status="failed")):
                read.return_value = value
                job.status, job.progress = "running", 0
                with self.assertRaises(RuntimeError):
                    service.complete_index_job(session, **ids, attempt=2)
                self.assertEqual((job.status, job.progress), ("running", 0))
            version.status = "embedding"
            read.return_value = version
            publisher.side_effect = None
            publisher.return_value = False
            with self.assertRaises(RuntimeError):
                service.complete_index_job(session, **ids, attempt=2)
            self.assertEqual(job.status, "running", "发布失败时不能完成任务")


if __name__ == "__main__":
    if not hasattr(service, "run_index_job") or not hasattr(service, "complete_index_job"):
        raise SystemExit("请先保存本轮 run_index_job、complete_index_job 和导入，再运行本脚本")
    unittest.main(verbosity=2)
