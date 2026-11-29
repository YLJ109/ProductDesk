"""解析 TXT、Markdown 和 PDF 文档。"""

from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from app.integrations.exceptions import FileStorageError
from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.mineru_client import parse_pdf
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


def read_parsed_document(content: bytes, *, parser_version: str | None) -> ParsedDocument:
    """校验保存过的解析正文，供预览和索引共同使用。"""
    try:
        document = ParsedDocument.model_validate_json(content)
    except ValidationError:
        raise FileStorageError("解析结果格式无效") from None
    if document.parser_version != parser_version:
        raise FileStorageError("解析结果与版本记录不一致")
    return document


def parse_text(content: bytes) -> ParsedDocument:
    """读取 UTF-8 文本，保留 Markdown 标记和缩进。"""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentParseError("文档不是有效的 UTF-8 文本") from exc
    if "\x00" in text:
        raise DocumentParseError("文档包含不支持的空字符")
    if not text.strip():
        raise DocumentParseError("文档没有可解析的正文")
    return ParsedDocument(parser_version="text-v1", blocks=[ParsedBlock(text=text, page_number=None)])


def parse_document(filename: str, content: bytes, *, heartbeat: Callable[[], bool] | None = None) -> ParsedDocument:
    """按扩展名选择解析器，PDF 等待期间可调用心跳函数。"""
    suffix = Path(filename).suffix.lower()  # 扩展名统一为小写

    if suffix in {".txt", ".md"}:
        return parse_text(content)  # 本地文本解析，不需要等待云端任务

    if suffix == ".pdf":
        return parse_pdf(content, heartbeat=heartbeat)  # 将心跳函数交给 PDF 解析器

    raise DocumentParseError("不支持的文件格式")
