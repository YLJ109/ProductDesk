"""原文件读取验证，仅使用临时目录，不连接数据库或外部服务。"""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.integrations import storage
from app.integrations.exceptions import FileStorageError


def main() -> None:
    checked = 0

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def denied(key, label):
        try:
            storage.read_upload(key)
        except FileStorageError:
            check(True, label)
        else:
            raise AssertionError(label)

    with TemporaryDirectory(prefix="productdesk-read-") as temp:
        root = Path(temp) / "storage"
        key = f"documents/{uuid4().hex}/source"
        target = root / key
        target.parent.mkdir(parents=True)
        settings = SimpleNamespace(storage_root=root, max_upload_bytes=16)
        with patch.object(storage, "get_settings", return_value=settings):
            content = "安装说明".encode("utf-8")
            target.write_bytes(content)
            check(storage.read_upload(key) == content, "原始字节完整返回")
            check(target.read_bytes() == content, "读取不会修改原文件")
            target.write_bytes(b"x" * 16)
            check(storage.read_upload(key) == b"x" * 16, "大小恰好等于上限时允许读取")
            target.write_bytes(b"x" * 17)
            denied(key, "超过上限一个字节时拒绝")
            target.write_bytes(b"")
            denied(key, "空文件被拒绝")
            target.unlink()
            denied(key, "不存在的文件被拒绝")
            target.mkdir()
            denied(key, "目录不能作为原文件读取")
            target.rmdir()
            target.write_bytes(content)
            for invalid in (
                "../outside.txt",
                "/etc/passwd",
                "C:/outside.txt",
                key.replace("/", "\\"),
                key + "/../other",
                "documents/not-a-uuid/source",
                key.replace("source", "result.json"),
            ):
                denied(invalid, "非法存储标识被拒绝")
            with patch.object(Path, "open", side_effect=PermissionError("test denied")):
                denied(key, "文件打开失败转换为存储异常")
            # 模拟链接解析到根目录外，跨平台验证路径边界而不要求创建符号链接权限。
            original_resolve = Path.resolve

            def resolve(path, *args, **kwargs):
                if path == target:
                    return Path(temp) / "outside.txt"
                return original_resolve(path, *args, **kwargs)

            with patch.object(Path, "resolve", resolve):
                denied(key, "实际路径位于存储根目录外时拒绝")
            check(target.read_bytes() == content, "失败检查未删除或修改原文件")
    check(not Path(temp).exists(), "临时测试目录已清理")
    print(f"原文件读取验证通过：{checked} 项")


if __name__ == "__main__":
    main()
