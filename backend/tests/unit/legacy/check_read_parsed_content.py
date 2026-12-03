"""解析产物读取验证：只使用临时文件，不访问数据库或云端。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.integrations import storage
from app.integrations.exceptions import FileStorageError


class ReadParsedContentTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="productdesk-parsed-read-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "storage"
        self.key = f"parsed/{uuid4().hex}/{uuid4().hex}.json"
        self.target = self.root / self.key
        self.target.parent.mkdir(parents=True)
        settings = patch.object(
            storage, "get_settings", return_value=SimpleNamespace(storage_root=self.root, max_parsed_bytes=16)
        )
        settings.start()
        self.addCleanup(settings.stop)

    def test_read_preserves_content_and_limit(self):
        content = b"x" * 16
        self.target.write_bytes(content)
        self.assertEqual(storage.read_parsed_content(self.key), content)
        self.assertEqual(self.target.read_bytes(), content)

    def test_empty_and_oversized(self):
        for content in (b"", b"x" * 17):
            self.target.write_bytes(content)
            with self.subTest(size=len(content)), self.assertRaises(FileStorageError):
                storage.read_parsed_content(self.key)

    def test_missing_file_and_directory(self):
        with self.assertRaises(FileStorageError):
            storage.read_parsed_content(self.key)
        self.target.mkdir()
        with self.assertRaises(FileStorageError):
            storage.read_parsed_content(self.key)

    def test_invalid_keys(self):
        for key in (
            "../outside.json",
            "/outside.json",
            "C:/outside.json",
            self.key.replace("/", "\\"),
            self.key + "/../x",
            "parsed/invalid/result.json",
            self.key.replace("parsed/", "chunks/"),
        ):
            with self.subTest(key=key), self.assertRaises(FileStorageError):
                storage.read_parsed_content(key)

    def test_reject_other_namespace_without_deleting_file(self):
        key = self.key.replace("parsed/", "chunks/")
        target = self.root / key
        target.parent.mkdir(parents=True)
        target.write_bytes(b"keep")
        with self.assertRaises(FileStorageError):
            storage.delete_parsed_content(key)
        self.assertEqual(target.read_bytes(), b"keep")

    def test_open_error(self):
        self.target.write_bytes(b"result")
        with patch.object(Path, "open", side_effect=PermissionError("private-path")):
            with self.assertRaises(FileStorageError) as caught:
                storage.read_parsed_content(self.key)
        self.assertNotIn("private-path", str(caught.exception))

    def test_resolved_path_outside_root(self):
        with patch.object(Path, "resolve", side_effect=[self.root, self.root.parent / "outside.json"]):
            with self.assertRaises(FileStorageError):
                storage.read_parsed_content(self.key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
