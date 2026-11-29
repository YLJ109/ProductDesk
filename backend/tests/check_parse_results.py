"""解析验收脚本检查：模拟文件读取，不连接数据库或云端。"""

import unittest
from unittest.mock import patch

from app.integrations.exceptions import FileStorageError
from scripts.check_parse_results import inspect_result


class ParseResultChecks(unittest.TestCase):
    def test_pending_does_not_read_file(self):
        with patch("scripts.check_parse_results.read_parsed_content") as read:
            for status in ("queued", "running", "failed"):
                self.assertFalse(inspect_result(status, "key", "text-v1")[0])
            read.assert_not_called()

    def test_missing_reference(self):
        self.assertFalse(inspect_result("succeeded", None, "text-v1")[0])
        self.assertFalse(inspect_result("succeeded", "key", None)[0])

    def test_valid_content(self):
        content = b'{"parser_version":"text-v1","blocks":[{"text":"hello"}]}'
        with patch("scripts.check_parse_results.read_parsed_content", return_value=content):
            ok, detail = inspect_result("succeeded", "key", "text-v1")
        self.assertTrue(ok)
        self.assertIn("字符数 5", detail)

    def test_invalid_content(self):
        for content in (b"broken", b'{"parser_version":"text-v1","blocks":[]}'):
            with patch("scripts.check_parse_results.read_parsed_content", return_value=content):
                self.assertFalse(inspect_result("succeeded", "key", "text-v1")[0])

    def test_parser_mismatch_and_whitespace(self):
        content = b'{"parser_version":"text-v1","blocks":[{"text":"  "}]}'
        with patch("scripts.check_parse_results.read_parsed_content", return_value=content):
            self.assertFalse(inspect_result("succeeded", "key", "other-v1")[0])
            self.assertFalse(inspect_result("succeeded", "key", "text-v1")[0])

    def test_storage_error_does_not_leak_path(self):
        with patch("scripts.check_parse_results.read_parsed_content", side_effect=FileStorageError("private/path")):
            ok, detail = inspect_result("succeeded", "key", "text-v1")
        self.assertFalse(ok)
        self.assertNotIn("private", detail)


if __name__ == "__main__":
    unittest.main()
