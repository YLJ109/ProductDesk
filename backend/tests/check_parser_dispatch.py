"""解析入口验证：PDF 使用模拟解析器，不访问云服务。"""

import unittest
from unittest.mock import patch

from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.parser import parse_document
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


class ParserDispatchTests(unittest.TestCase):
    def test_text_preserves_content(self):
        content = "# 产品说明\n保留正文和换行\n".encode("utf-8")
        with patch("app.modules.rag.parser.parse_pdf") as pdf_parser:
            for filename in ("说明.txt", "说明.TXT", "说明.md", "说明.MD"):
                with self.subTest(filename=filename):
                    result = parse_document(filename, content)
                    self.assertEqual(result.blocks[0].text, content.decode("utf-8"))
            pdf_parser.assert_not_called()

    def test_pdf_dispatch(self):
        expected = ParsedDocument(parser_version="mineru-vlm-v1", blocks=[ParsedBlock(text="PDF 正文")])
        for filename in ("说明.pdf", "说明.PDF"):
            with self.subTest(filename=filename):
                with patch("app.modules.rag.parser.parse_pdf", return_value=expected) as pdf_parser:
                    with patch("app.modules.rag.parser.parse_text") as text_parser:
                        self.assertIs(parse_document(filename, b"pdf-content"), expected)
                        pdf_parser.assert_called_once_with(b"pdf-content", heartbeat=None)
                        text_parser.assert_not_called()

    def test_pdf_failure_propagates(self):
        error = DocumentParseError("模拟 PDF 解析失败")
        with patch("app.modules.rag.parser.parse_pdf", side_effect=error):
            with self.assertRaises(DocumentParseError) as caught:
                parse_document("说明.pdf", b"pdf-content")
            self.assertIs(caught.exception, error)

    def test_heartbeat_is_passed_without_calling_it(self):
        def heartbeat():
            raise AssertionError("入口只传递函数，不应调用")

        with patch("app.modules.rag.parser.parse_pdf") as pdf_parser:
            parse_document("manual.pdf", b"pdf", heartbeat=heartbeat)
            pdf_parser.assert_called_once_with(b"pdf", heartbeat=heartbeat)

    def test_unsupported_format_calls_no_parser(self):
        for filename in ("说明.docx", "说明", "说明.txt.exe"):
            with self.subTest(filename=filename):
                with patch("app.modules.rag.parser.parse_pdf") as pdf_parser:
                    with patch("app.modules.rag.parser.parse_text") as text_parser:
                        with self.assertRaises(DocumentParseError):
                            parse_document(filename, b"content")
                        pdf_parser.assert_not_called()
                        text_parser.assert_not_called()

    def test_empty_text_fails(self):
        with self.assertRaises(DocumentParseError):
            parse_document("empty.txt", b"")


if __name__ == "__main__":
    unittest.main(verbosity=2)
