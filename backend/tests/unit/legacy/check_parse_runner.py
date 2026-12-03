"""解析流程验证：真实临时文件和文本解析，数据库操作替换为模拟函数。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from app.integrations.exceptions import FileStorageError
from app.modules.knowledge.services import processing
from app.modules.rag.exceptions import DocumentParseError


class ParseRunnerTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="productdesk-runner-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace_id, self.job_id, self.version_id = (uuid4() for _ in range(3))
        self.source_key = f"documents/{uuid4().hex}/source"
        self.source_path = self.root / self.source_key
        self.source_path.parent.mkdir(parents=True)
        self.source_path.write_bytes("# 手册\n安装步骤".encode("utf-8"))
        self.session = Mock()
        self.start = self.replace("start_parse_job", return_value=1)
        self.inputs = self.replace(
            "get_parse_job_input",
            return_value=processing.ParseJobInput(
                document_version_id=self.version_id, filename="手册.md", object_key=self.source_key
            ),
        )
        self.complete = self.replace("complete_parse_job", return_value=True)
        self.fail_job = self.replace("fail_parse_job", return_value=True)
        settings = patch.object(
            processing.storage,
            "get_settings",
            return_value=SimpleNamespace(storage_root=self.root, max_upload_bytes=1024, max_parsed_bytes=2048),
        )
        settings.start()
        self.addCleanup(settings.stop)

    def replace(self, name, **kwargs):
        replacement = patch.object(processing, name, **kwargs)
        mock = replacement.start()
        self.addCleanup(replacement.stop)
        return mock

    def run_job(self, heartbeat=None):
        return processing.run_parse_job(
            self.session, workspace_id=self.workspace_id, job_id=self.job_id, heartbeat=heartbeat
        )

    def test_heartbeat_binds_claimed_attempt(self):
        self.start.return_value = 7
        heartbeat = Mock(return_value=True)
        original = processing.parse_document

        def parse(filename, content, *, heartbeat):
            self.assertTrue(heartbeat())
            return original(filename, content)

        with patch.object(processing, "parse_document", side_effect=parse):
            self.assertTrue(self.run_job(heartbeat))
        self.assertEqual(heartbeat.call_count, 3)
        self.assertTrue(all(call.args == (7,) for call in heartbeat.call_args_list))

    def test_heartbeat_lost_before_read(self):
        self.source_path.unlink()
        self.assertFalse(self.run_job(Mock(return_value=False)))
        self.fail_job.assert_not_called()
        self.complete.assert_not_called()
        self.assertEqual(self.artifacts(), [])

    def test_heartbeat_lost_before_save(self):
        self.assertFalse(self.run_job(Mock(side_effect=[True, False])))
        self.fail_job.assert_not_called()
        self.complete.assert_not_called()
        self.assertEqual(self.artifacts(), [])

    def test_heartbeat_database_failure_stops_processing(self):
        with self.assertRaisesRegex(RuntimeError, "heartbeat unavailable"):
            self.run_job(Mock(side_effect=RuntimeError("heartbeat unavailable")))
        self.complete.assert_not_called()
        self.assertEqual(self.artifacts(), [])

    def artifacts(self):
        return list(self.root.glob("parsed/*/*.json"))

    def test_success_keeps_valid_artifact(self):
        self.assertTrue(self.run_job())
        files = self.artifacts()
        self.assertEqual(len(files), 1)
        result = json.loads(files[0].read_text(encoding="utf-8"))
        self.assertEqual(result["blocks"][0]["text"], "# 手册\n安装步骤")
        self.assertEqual(result["parser_version"], "text-v1")
        self.assertEqual(self.root / self.complete.call_args.kwargs["object_key"], files[0])
        self.assertEqual(self.complete.call_args.kwargs["attempt"], 1)
        self.fail_job.assert_not_called()

    def test_unclaimed_job_does_no_work(self):
        self.start.return_value = None
        self.assertFalse(self.run_job())
        self.inputs.assert_not_called()
        self.complete.assert_not_called()
        self.assertEqual(self.artifacts(), [])

    def test_lost_execution_stops_before_read(self):
        self.inputs.return_value = None
        self.source_path.unlink()
        self.assertFalse(self.run_job())
        self.fail_job.assert_not_called()
        self.complete.assert_not_called()

    def test_parse_error_marks_failure_and_propagates(self):
        self.source_path.write_bytes(b"\xff")
        with self.assertRaises(DocumentParseError):
            self.run_job()
        self.assertEqual(self.fail_job.call_args.kwargs["error_code"], "document_parse_failed")
        self.complete.assert_not_called()
        self.assertEqual(self.artifacts(), [])

    def test_read_error_marks_storage_failure(self):
        self.source_path.unlink()
        with self.assertRaises(FileStorageError):
            self.run_job()
        self.assertEqual(self.fail_job.call_args.kwargs["error_code"], "file_storage_failed")
        self.complete.assert_not_called()

    def test_save_error_marks_storage_failure(self):
        with patch.object(processing.storage, "save_parsed_content", side_effect=FileStorageError("模拟写入失败")):
            with self.assertRaises(FileStorageError):
                self.run_job()
        self.assertEqual(self.fail_job.call_args.kwargs["error_code"], "file_storage_failed")
        self.complete.assert_not_called()

    def test_rejected_completion_removes_only_new_artifact(self):
        existing = processing.storage.save_parsed_content(self.version_id, b"existing")
        self.complete.return_value = False
        self.assertFalse(self.run_job())
        self.assertEqual(self.artifacts(), [self.root / existing])
        self.assertEqual((self.root / existing).read_bytes(), b"existing")
        self.assertTrue(self.source_path.exists())

    def test_uncertain_commit_preserves_artifact(self):
        self.complete.side_effect = RuntimeError("模拟提交连接中断")
        with self.assertRaisesRegex(RuntimeError, "提交连接中断"):
            self.run_job()
        self.assertEqual(len(self.artifacts()), 1)
        self.fail_job.assert_not_called()

    def test_cleanup_error_is_not_reported_as_success(self):
        self.complete.return_value = False
        with patch.object(processing.storage, "delete_parsed_content", side_effect=FileStorageError("模拟清理失败")):
            with self.assertRaises(FileStorageError):
                self.run_job()
        self.assertEqual(len(self.artifacts()), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
