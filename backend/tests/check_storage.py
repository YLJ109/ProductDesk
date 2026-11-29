"""存储工具验证：仅使用临时目录，不连接数据库或 Redis。"""

import hashlib
from dataclasses import FrozenInstanceError
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.integrations import storage
from app.integrations.exceptions import FileStorageError
from app.modules.knowledge.exceptions import UploadTooLargeError, UploadValidationError


def main() -> None:
    checked = 0

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def denied(action, error, label):
        try:
            action()
        except error:
            check(True, label)
        else:
            raise AssertionError(label)

    with TemporaryDirectory(prefix="productdesk-storage-") as temp:
        root = Path(temp)
        settings = SimpleNamespace(storage_root=root, max_upload_bytes=150_000)

        def files():
            return {path.relative_to(root) for path in root.rglob("*") if path.is_file()}

        class TrackingFile(BytesIO):
            def read(self, size=-1):
                assert size == 64 * 1024, "必须按固定块大小读取"
                return super().read(size)

        with patch.object(storage, "get_settings", return_value=settings):
            content = b"abc123" * 20_000
            source = TrackingFile(content)
            source.seek(100)
            result = storage.save_upload(source)
            target = root / result.object_key
            check(target.read_bytes() == content, "从文件开头读取，跨多个数据块完整保存")
            check(result.size_bytes == len(content), "返回实际文件大小")
            check(result.content_hash == hashlib.sha256(content).hexdigest(), "摘要与原始内容一致")
            check(
                not Path(result.object_key).is_absolute() and target.resolve().is_relative_to(root),
                "返回相对存储标识，文件位于临时根目录内",
            )
            second = storage.save_upload(BytesIO(content))
            check(
                second.object_key != result.object_key and second.content_hash == result.content_hash,
                "相同内容使用不同随机路径，摘要相同",
            )
            denied(lambda: setattr(result, "size_bytes", 1), FrozenInstanceError, "保存结果不可直接修改")

            settings.max_upload_bytes = 3
            exact = storage.save_upload(BytesIO(b"abc"))
            check(exact.size_bytes == 3, "大小恰好等于限制时允许保存")
            before = files()
            denied(lambda: storage.save_upload(BytesIO(b"abcd")), UploadTooLargeError, "超过限制时抛出大小错误")
            check(files() == before, "超限文件被清理")
            denied(lambda: storage.save_upload(BytesIO()), UploadValidationError, "空文件被拒绝")
            check(files() == before, "空文件没有残留")

            class ReadFailure(BytesIO):
                def read(self, size=-1):
                    if self.tell():
                        raise OSError("模拟读取中断")
                    return super().read(size)

            settings.max_upload_bytes = 150_000
            denied(
                lambda: storage.save_upload(ReadFailure(content)),
                FileStorageError,
                "读到一半发生 IO 错误时转换为存储异常",
            )
            check(files() == before, "读取中断后删除残缺文件")

            # 路径碰撞不得覆盖或删除已有文件。
            fixed_id = uuid4()
            collision = root / "documents" / fixed_id.hex / "source"
            collision.parent.mkdir(parents=True)
            collision.write_bytes(b"keep-original")
            with patch.object(storage, "uuid4", return_value=fixed_id):
                denied(lambda: storage.save_upload(BytesIO(b"new")), FileStorageError, "已有文件路径被拒绝覆盖")
            check(collision.read_bytes() == b"keep-original", "路径碰撞后原文件保持不变")

            # 模拟清理失败；只影响临时目录，退出 mock 后由 TemporaryDirectory 清理。
            with patch.object(Path, "unlink", side_effect=OSError("模拟无删除权限")):
                denied(lambda: storage.save_upload(BytesIO()), FileStorageError, "清理失败时报告存储异常")

    check(not root.exists(), "本轮临时目录已完整清理")
    print(f"文件存储验证通过：{checked} 项")


if __name__ == "__main__":
    main()
