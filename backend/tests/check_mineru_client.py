"""MinerU 适配验证：模拟 SDK，不访问云端。"""

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
from mineru.exceptions import MinerUError
from pydantic import SecretStr

from app.modules.rag import mineru_client
from app.modules.rag.exceptions import DocumentParseError


class MineruClientTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            mineru_api_base="https://mineru.net/api/v4",
            mineru_api_token=SecretStr("test-token"),
            mineru_max_wait_seconds=600,
            max_upload_bytes=100,
        )
        self.source = None

    def run_parse(self, result=None, error=None, heartbeat=None):
        def submit(source, **options):
            self.source = Path(source)
            self.assertEqual(self.source.suffix, ".pdf")
            self.assertEqual(self.source.read_bytes(), b"test-pdf")
            self.assertEqual(options, {"model": "vlm"})
            if error:
                raise error
            return "batch-test"

        with patch.object(mineru_client, "get_settings", return_value=self.settings):
            with patch.object(mineru_client, "MinerU") as factory:
                client = factory.return_value.__enter__.return_value
                client.submit.side_effect = submit
                with patch.object(mineru_client, "wait_for_parse_result", return_value=result) as wait:
                    try:
                        return mineru_client.parse_pdf(b"test-pdf", heartbeat=heartbeat)
                    finally:
                        if client.submit.called and error is None:
                            wait.assert_called_once_with(client, "batch-test", heartbeat=heartbeat)
                        else:
                            wait.assert_not_called()
                        factory.assert_called_once_with(token="test-token", base_url=self.settings.mineru_api_base)
                        factory.return_value.__exit__.assert_called_once()
                        if self.source:
                            self.assertFalse(self.source.parent.exists(), "成功或失败后均清理临时文件")

    def test_heartbeat_passed_to_polling(self):
        heartbeat = Mock(return_value=True)
        self.run_parse(SimpleNamespace(state="done", markdown="正文"), heartbeat=heartbeat)
        heartbeat.assert_called_once_with()

    def test_expired_execution_never_uploads(self):
        with self.assertRaisesRegex(DocumentParseError, "执行权"):
            self.run_parse(heartbeat=lambda: False)
        self.assertIsNone(self.source)

    def test_success_preserves_markdown(self):
        result = self.run_parse(SimpleNamespace(state="done", markdown="# 标题\n正文\n"))
        self.assertEqual(result.parser_version, "mineru-vlm-v1")
        self.assertEqual(result.blocks[0].text, "# 标题\n正文\n")
        self.assertIsNone(result.blocks[0].page_number)

    def test_failed_or_empty_result(self):
        for state, text in (("failed", "正文"), ("running", "正文"), ("done", None), ("done", " \n")):
            with self.subTest(state=state, text=text), self.assertRaises(DocumentParseError):
                self.run_parse(SimpleNamespace(state=state, markdown=text))

    def test_known_errors_are_converted_without_details(self):
        for error in (
            MinerUError("failure", "private-detail"),
            httpx.ConnectError("private-detail"),
            OSError("private-detail"),
        ):
            with self.subTest(error=type(error).__name__), self.assertRaises(DocumentParseError) as caught:
                self.run_parse(error=error)
            self.assertNotIn("private-detail", str(caught.exception))

    def test_invalid_inputs_do_not_create_client(self):
        for token, content in (("", b"pdf"), ("test-token", b""), ("test-token", b"x" * 101)):
            self.settings.mineru_api_token = SecretStr(token)
            with patch.object(mineru_client, "get_settings", return_value=self.settings):
                with patch.object(mineru_client, "MinerU") as factory, self.assertRaises(DocumentParseError):
                    mineru_client.parse_pdf(content)
                factory.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
