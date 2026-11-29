"""版本任务定位验证：确认复用原有任务权限业务。"""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from app.modules.knowledge.exceptions import JobNotFoundError
from app.modules.knowledge.services import job as service


class JobVersionLookupTests(unittest.TestCase):
    def setUp(self):
        self.session = Mock()
        self.args = dict(workspace_id=uuid4(), version_id=uuid4(), user_id=uuid4())
        self.job = SimpleNamespace(id=uuid4())

    def test_delegates_to_permission_checked_query(self):
        with patch.object(service.job_repository, "get_parse_job_by_version", return_value=self.job) as lookup:
            with patch.object(service, "get_job", return_value=object()) as get:
                result = service.get_parse_job_for_version(self.session, **self.args)
                self.assertIs(result, get.return_value)
                lookup.assert_called_once_with(
                    self.session, workspace_id=self.args["workspace_id"], version_id=self.args["version_id"]
                )
                get.assert_called_once_with(
                    self.session,
                    workspace_id=self.args["workspace_id"],
                    job_id=self.job.id,
                    user_id=self.args["user_id"],
                )

    def test_missing(self):
        with patch.object(service.job_repository, "get_parse_job_by_version", return_value=None):
            with patch.object(service, "get_job") as get:
                with self.assertRaises(JobNotFoundError):
                    service.get_parse_job_for_version(self.session, **self.args)
                get.assert_not_called()

    def test_permission_error_propagates(self):
        with patch.object(service.job_repository, "get_parse_job_by_version", return_value=self.job):
            with patch.object(service, "get_job", side_effect=JobNotFoundError("hidden")):
                with self.assertRaises(JobNotFoundError):
                    service.get_parse_job_for_version(self.session, **self.args)


if __name__ == "__main__":
    unittest.main(verbosity=2)
