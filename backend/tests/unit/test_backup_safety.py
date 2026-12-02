"""备份恢复拒绝危险输入，保护现有目标。"""

import io
import json
import tarfile
from unittest.mock import MagicMock

import pytest

from scripts.backup_restore import digest, restore, validate_archive


@pytest.mark.parametrize(
    "name,kind", [("../escape", tarfile.REGTYPE), ("/absolute", tarfile.REGTYPE), ("link", tarfile.SYMTYPE)]
)
def test_archive_rejects_unsafe_members(tmp_path, name, kind):
    """即使哈希一致，路径穿越和链接也不能恢复。"""
    path = tmp_path / "files.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        item = tarfile.TarInfo(name)
        item.type = kind
        archive.addfile(item, io.BytesIO())
    with pytest.raises(ValueError, match="不安全"):
        validate_archive(path)


def test_restore_rejects_corruption_before_writing(tmp_path):
    """损坏包不能执行 pg_restore。"""
    (tmp_path / "database.dump").write_bytes(b"damaged")
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {"format": 1, "source_project": "source", "files": {"database.dump": "wrong", "files.tar.gz": "wrong"}}
        )
    )
    deployment = MagicMock(project="target")
    with pytest.raises(ValueError, match="校验和"):
        restore(deployment, tmp_path)
    deployment.sql.assert_not_called()
    deployment.run.assert_not_called()


def test_restore_rejects_nonempty_files_with_empty_database(tmp_path):
    """数据库为空也不能覆盖已有文件卷。"""
    (tmp_path / "database.dump").write_bytes(b"fixture")
    with tarfile.open(tmp_path / "files.tar.gz", "w:gz"):
        pass
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "format": 1,
                "source_project": "source",
                "files": {name: digest(tmp_path / name) for name in ("database.dump", "files.tar.gz")},
            }
        )
    )
    deployment = MagicMock(project="target")
    deployment.sql.return_value = "0"
    deployment.run.return_value = b"/data/storage/existing"
    with pytest.raises(ValueError, match="文件卷非空"):
        restore(deployment, tmp_path)
    deployment.files.assert_not_called()
    assert deployment.run.call_count == 1
    assert "find" in deployment.run.call_args.args
