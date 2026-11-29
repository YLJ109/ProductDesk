"""超时收尾事务测试：模拟仓储，不连接数据库。"""

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge.services import processing


class ParseExpiryTests(unittest.TestCase):
    def setUp(self):
        self.session = MagicMock()
        self.args = dict(workspace_id=uuid4(), job_id=uuid4(), attempt=3, cutoff=datetime.now(UTC))
        self.version_id = uuid4()
        replacements = (
            patch.object(
                processing.job_repository,
                "get_job_by_id",
                return_value=SimpleNamespace(document_version_id=self.version_id),
            ),
            patch.object(processing.job_repository, "fail_stale_parse_job", return_value=True),
            patch.object(processing.document_repository, "mark_document_parse_failed", return_value=True),
        )
        self.get_job, self.expire, self.mark = [replacement.start() for replacement in replacements]
        for replacement in replacements:
            self.addCleanup(replacement.stop)

    def test_success(self):
        self.assertTrue(processing.expire_parse_job(self.session, **self.args))
        self.expire.assert_called_once_with(self.session, **self.args)
        self.mark.assert_called_once_with(
            self.session, workspace_id=self.args["workspace_id"], version_id=self.version_id
        )

    def test_missing_job(self):
        self.get_job.return_value = None
        self.assertFalse(processing.expire_parse_job(self.session, **self.args))
        self.expire.assert_not_called()
        self.mark.assert_not_called()

    def test_recovered_job_does_not_change_version(self):
        self.expire.return_value = False
        self.assertFalse(processing.expire_parse_job(self.session, **self.args))
        self.mark.assert_not_called()

    def test_version_failure_rolls_back(self):
        self.mark.return_value = False
        with self.assertRaises(RuntimeError):
            processing.expire_parse_job(self.session, **self.args)
        self.assertIs(self.session.begin.return_value.__exit__.call_args.args[0], RuntimeError)

    def test_commit_error_propagates(self):
        self.session.begin.return_value.__exit__.side_effect = RuntimeError("commit failure")
        with self.assertRaisesRegex(RuntimeError, "commit failure"):
            processing.expire_parse_job(self.session, **self.args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
