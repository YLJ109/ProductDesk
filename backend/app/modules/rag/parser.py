from collections.abc import Callable
from pathlib import Path

from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.mineru_client import parse_pdf
from app.modules.rag.schemas import ParsedDocument
from app.modules.rag.text_parser import parse_text


def parse_document(filename: str, content: bytes, *, heartbeat: Callable[[], bool] | None = None) -> ParsedDocument:
    """按扩展名选择解析器，PDF 等待期间可调用心跳函数。"""
    suffix = Path(filename).suffix.lower()  # 扩展名统一为小写

    if suffix in {".txt", ".md"}:
        return parse_text(content)  # 本地文本解析，不需要等待云端任务

    if suffix == ".pdf":
        return parse_pdf(content, heartbeat=heartbeat)  # 将心跳函数交给 PDF 解析器

    raise DocumentParseError("不支持的文件格式")
