from collections.abc import Iterator  # 可逐个返回结果的迭代器

from langchain_core.document_loaders import BaseLoader  # LangChain 加载器基类
from langchain_core.documents import Document  # LangChain 标准文档对象

from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


class TextDocumentLoader(BaseLoader):
    """将已经受限读取的 TXT、Markdown 字节加载为 LangChain 文档。"""

    def __init__(self, content: bytes) -> None:
        self.content = content  # 文件原始字节，不接收客户端传入的服务器路径

    def lazy_load(self) -> Iterator[Document]:
        try:
            text = self.content.decode("utf-8-sig")  # 解码 UTF-8，兼容文件开头的 BOM
        except UnicodeDecodeError as exc:
            raise DocumentParseError("文档不是有效的 UTF-8 文本") from exc

        if "\x00" in text:
            raise DocumentParseError("文档包含不支持的空字符")

        if not text.strip():
            raise DocumentParseError("文档没有可解析的正文")

        yield Document(page_content=text, metadata={"parser_version": "text-v1"})  # 保留换行、缩进和 Markdown 标记


def parse_text(content: bytes) -> ParsedDocument:
    """通过 LangChain 加载文本，转换为项目内部解析结果。"""
    documents = TextDocumentLoader(content).load()  # 调用基类提供的加载方法
    blocks = [ParsedBlock(text=document.page_content, page_number=None) for document in documents]
    return ParsedDocument(parser_version="text-v1", blocks=blocks)
