"""解析产物存储验证，仅使用临时目录。"""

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

    def denied(action, label):
        try:
            action()
        except FileStorageError:
            check(True, label)
        else:
            raise AssertionError(label)

    with TemporaryDirectory(prefix="productdesk-parsed-") as temp:
        root = Path(temp)
        version = uuid4()
        content = '{"text":"安装说明"}'.encode("utf-8")
        with patch.object(
            storage, "get_settings", return_value=SimpleNamespace(storage_root=root, max_parsed_bytes=2048)
        ):
            denied(
                lambda: storage.save_parsed_content(version, b"x" * 2049), "拒绝超过读取上限的产物，避免保存后无法预览"
            )
            key = storage.save_parsed_content(version, content)
            check(key.startswith(f"parsed/{version.hex}/") and key.endswith(".json"), "结果标识包含版本编号")
            check((root / key).read_bytes() == content, "结果完整保存")
            other = storage.save_parsed_content(version, content)
            check(other != key, "同一版本每次保存使用独立文件")
            denied(lambda: storage.save_parsed_content(version, b""), "拒绝空结果")
            fixed = uuid4()
            with patch.object(storage, "uuid4", return_value=fixed):
                existing = storage.save_parsed_content(version, content)
                denied(lambda: storage.save_parsed_content(version, b"replacement"), "路径碰撞时拒绝覆盖")
                check((root / existing).read_bytes() == content, "碰撞不修改或删除已有结果")

            original_open = Path.open

            class BrokenWriter:
                def __init__(self, file):
                    self.file = file

                def __enter__(self):
                    return self

                def write(self, value):
                    self.file.write(value[:3])
                    raise OSError("simulated disk failure")

                def __exit__(self, *args):
                    self.file.close()

            def broken_open(path, mode="r", *args, **kwargs):
                file = original_open(path, mode, *args, **kwargs)
                return BrokenWriter(file) if mode == "xb" else file

            before = set(root.rglob("*.json"))
            with patch.object(Path, "open", broken_open):
                denied(lambda: storage.save_parsed_content(version, content), "写入中断转换为存储异常")
            check(set(root.rglob("*.json")) == before, "写入中断清理残缺文件")
            storage.delete_parsed_content(key)
            check(not (root / key).exists() and (root / other).exists(), "只删除指定产物")
            storage.delete_parsed_content(key)
            check(True, "重复清理不存在的产物不报错")
            for invalid in (
                "../outside.json",
                f"documents/{version.hex}/source",
                f"parsed/{version.hex}/bad.json",
                other.replace("/", "\\"),
            ):
                denied(lambda: storage.delete_parsed_content(invalid), "拒绝非法清理标识")
            with patch.object(Path, "unlink", side_effect=PermissionError("simulated denial")):
                denied(lambda: storage.delete_parsed_content(other), "清理权限错误转换为存储异常")
            check((root / other).read_bytes() == content, "失败清理不会修改文件内容")
    check(not root.exists(), "临时目录已清理")
    print(f"解析产物存储验证通过：{checked} 项")


if __name__ == "__main__":
    main()
