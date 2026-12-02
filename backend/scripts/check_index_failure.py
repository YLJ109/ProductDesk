"""验证索引失败收尾的业务分支；模拟仓库，不连接数据库和模型。"""

from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.knowledge.services import processing as service


def main() -> None:
    if not hasattr(service, "fail_index_job"):
        raise SystemExit("请先在 processing.py 保存 fail_index_job，再运行本脚本")

    workspace_id, job_id, version_id = [uuid4() for _ in range(3)]
    session = MagicMock()
    job = SimpleNamespace(status="running", error_code=None, progress=35, document_version_id=version_id)
    version = SimpleNamespace(status="chunking", parsed_object_key="parsed/result.json")

    def fail():
        return service.fail_index_job(session, workspace_id=workspace_id, job_id=job_id, attempt=2)

    with ExitStack() as stack:
        lock = stack.enter_context(patch.object(service.job_repository, "lock_running_index_job", return_value=job))
        reader = stack.enter_context(
            patch.object(service.document_repository, "get_document_version", return_value=version)
        )
        for status in ("chunking", "embedding"):
            job.status, job.error_code, version.status = "running", None, status
            assert fail() is True
            assert job.status == version.status == "failed"
            assert job.error_code == "index_failed" and job.progress == 35
            assert version.parsed_object_key == "parsed/result.json"
        lock.assert_called_with(session, workspace_id=workspace_id, job_id=job_id, attempt=2)
        reader.assert_called_with(session, workspace_id=workspace_id, version_id=version_id)
        print("通过：切分或向量化失败时同步状态，保留进度和解析正文")

        lock.return_value = None
        reader.reset_mock()
        assert fail() is False
        reader.assert_not_called()
        print("通过：仓库拒绝当前轮次时，不继续修改文档")

        lock.return_value = job
        for result in (None, SimpleNamespace(status="published"), SimpleNamespace(status="ready")):
            reader.return_value = result
            job.status, job.error_code = "running", None
            try:
                fail()
            except RuntimeError:
                pass
            else:
                raise AssertionError("版本不存在或状态不符时必须拒绝收尾")
            assert job.status == "running" and job.error_code is None
            if result is not None:
                assert result.status in ("published", "ready")
        print("通过：异常版本不会被改成失败；数据库提交及并发需另做集成验证")


if __name__ == "__main__":
    main()
