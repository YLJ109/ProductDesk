"""文本切分检查，使用真实 LangChain，不访问数据库或模型服务。"""

import unittest

from langchain_core.documents import Document

from app.modules.rag.chunker import split_document
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


def document(*blocks: ParsedBlock) -> ParsedDocument:
    return ParsedDocument(parser_version="test-v1", blocks=list(blocks))


class ChunkerChecks(unittest.TestCase):
    def test_markdown_headings_and_long_sections(self):
        original = document(ParsedBlock(text="# 安装\n" + "关闭电源。" * 20 + "\n# 保养\n清理灰尘。", page_number=2))
        chunks = split_document(original, content_format="markdown", chunk_size=30, chunk_overlap=5)
        self.assertEqual({chunk.metadata["heading_1"] for chunk in chunks}, {"安装", "保养"})
        self.assertTrue(all(len(chunk.page_content) <= 30 and chunk.metadata["page_number"] == 2 for chunk in chunks))
        self.assertTrue(chunks[0].page_content.startswith("# 安装"))
        self.assertEqual([chunk.metadata["chunk_index"] for chunk in chunks], list(range(len(chunks))))

    def test_markdown_empty_and_no_headings(self):
        chunks = split_document(
            document(ParsedBlock(text="普通段落。")), content_format="markdown", chunk_size=30, chunk_overlap=5
        )
        self.assertEqual(chunks[0].page_content, "普通段落。")
        with self.assertRaises(ValueError):
            split_document(
                document(ParsedBlock(text=" \n ")), content_format="markdown", chunk_size=30, chunk_overlap=5
            )

    def test_invalid_format(self):
        with self.assertRaises(ValueError):
            split_document(document(ParsedBlock(text="正文")), content_format="pdf", chunk_size=30, chunk_overlap=5)

    def test_parameters_and_repeatability(self):
        original = document(ParsedBlock(text="abcdefghijklmnopqrstuvwxyz"))
        first = split_document(original, chunk_size=10, chunk_overlap=2, content_format="text")
        second = split_document(original, chunk_size=8, chunk_overlap=1, content_format="text")
        self.assertNotEqual(first, second)
        self.assertEqual(first, split_document(original, chunk_size=10, chunk_overlap=2, content_format="text"))

    def test_short_text_preserved(self):
        chunks = split_document(
            document(ParsedBlock(text="设备安装说明。")), content_format="text", chunk_size=1000, chunk_overlap=150
        )
        self.assertEqual(len(chunks), 1)
        self.assertIsInstance(chunks[0], Document)
        self.assertEqual(chunks[0].page_content, "设备安装说明。")
        self.assertIsNone(chunks[0].metadata["page_number"])

    def test_source_and_global_index(self):
        original = document(ParsedBlock(text="甲" * 25, page_number=2), ParsedBlock(text="乙" * 25, page_number=7))
        chunks = split_document(original, chunk_size=10, chunk_overlap=2, content_format="text")
        self.assertEqual([chunk.metadata["chunk_index"] for chunk in chunks], list(range(len(chunks))))
        for chunk in chunks:
            block_index = chunk.metadata["block_index"]
            self.assertEqual(chunk.metadata["page_number"], (2, 7)[block_index])
            self.assertEqual(set(chunk.page_content), {("甲", "乙")[block_index]})

    def test_chinese_length_and_content(self):
        text = "设备安装前，请关闭电源。检查接线！确认无误后启动。" * 20
        chunks = split_document(document(ParsedBlock(text=text)), chunk_size=35, chunk_overlap=0, content_format="text")
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(0 < len(chunk.page_content) <= 35 for chunk in chunks))
        self.assertEqual("".join(chunk.page_content for chunk in chunks), text)

    def test_overlap_on_unbroken_text(self):
        chunks = split_document(
            document(ParsedBlock(text="abcdefghijklmnopqrstuvwxyz")),
            chunk_size=10,
            chunk_overlap=3,
            content_format="text",
        )
        for previous, current in zip(chunks, chunks[1:]):
            self.assertEqual(previous.page_content[-3:], current.page_content[:3])

    def test_invalid_parameters(self):
        original = document(ParsedBlock(text="正文"))
        for size, overlap in ((0, 0), (-1, 0), (10, -1), (10, 10), (10, 11)):
            with self.subTest(size=size, overlap=overlap), self.assertRaises(ValueError):
                split_document(original, chunk_size=size, chunk_overlap=overlap, content_format="text")

    def test_blank_document_rejected(self):
        with self.assertRaises(ValueError):
            split_document(
                document(ParsedBlock(text=" \n\t ")), content_format="text", chunk_size=1000, chunk_overlap=150
            )

    def test_blank_block_keeps_source_index(self):
        original = document(ParsedBlock(text="  "), ParsedBlock(text="正文", page_number=3))
        chunk = split_document(original, content_format="text", chunk_size=1000, chunk_overlap=150)[0]
        self.assertEqual(
            chunk.metadata, {"chunk_index": 0, "block_index": 1, "page_number": 3, "start_index": 0, "section_index": 0}
        )

    def test_source_offsets(self):
        # 重复正文、空白和多块来源均应能通过字符位置还原对应片段。
        original = document(
            ParsedBlock(text="  安装步骤。检查电源。\n" * 5), ParsedBlock(text="abcdefghijklmnopqrstuvwxyz")
        )
        chunks = split_document(original, chunk_size=20, chunk_overlap=3, content_format="text")
        for chunk in chunks:
            source = original.blocks[chunk.metadata["block_index"]].text
            start = chunk.metadata["start_index"]
            self.assertGreaterEqual(start, 0)
            self.assertEqual(source[start : start + len(chunk.page_content)], chunk.page_content)

    def test_metadata_independence_and_input_unchanged(self):
        original = document(ParsedBlock(text="甲" * 25, page_number=2))
        snapshot = original.model_dump()
        chunks = split_document(original, chunk_size=10, chunk_overlap=2, content_format="text")
        chunks[0].metadata["page_number"] = 99
        self.assertEqual(chunks[1].metadata["page_number"], 2)
        self.assertEqual(original.model_dump(), snapshot)


if __name__ == "__main__":
    unittest.main()
