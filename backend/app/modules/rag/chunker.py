"""按正文格式切分文档，保留标题和来源信息。"""

from hashlib import sha256
from typing import Literal  # 限定正文格式只能是 text 或 markdown
from uuid import UUID, uuid4, uuid5

from langchain_core.documents import Document  # LangChain 文档：正文和元数据
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from app.modules.rag.schemas import ParsedDocument  # 项目已有的解析结果

TEXT_SEPARATORS = ["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""]  # 按段落、句子逐级切分
MARKDOWN_HEADERS = [("#" * level, f"heading_{level}") for level in range(1, 7)]  # 一级到六级标题


def _text_splitter(chunk_size: int, chunk_overlap: int) -> RecursiveCharacterTextSplitter:
    """父子片段共用分隔符、偏移记录和标点保留规则。"""
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=TEXT_SEPARATORS,
        keep_separator="end",
        add_start_index=True,
    )


def split_document(
    document: ParsedDocument,
    *,
    content_format: Literal["text", "markdown"],
    chunk_size: int,
    chunk_overlap: int,
    heading_level: int = 6,
) -> list[Document]:
    """按标题和长度切分正文，长度单位为字符。"""
    if content_format not in ("text", "markdown"):
        raise ValueError("正文格式只支持 text 或 markdown")
    if not 1 <= heading_level <= 6:
        raise ValueError("标题层级必须在 1 到 6 之间")
    if chunk_size <= 0:
        raise ValueError("片段长度必须大于零")
    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError("重叠长度必须大于等于零，并且小于片段长度")

    text_splitter = _text_splitter(chunk_size, chunk_overlap)
    markdown_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=MARKDOWN_HEADERS[:heading_level],
        strip_headers=False,  # 正文保留标题
    )

    sections: list[Document] = []

    for block_index, block in enumerate(document.blocks):
        if content_format == "markdown":
            block_sections = markdown_splitter.split_text(block.text)
        else:
            block_sections = [Document(page_content=block.text)]

        for section_index, section in enumerate(block_sections):
            section.metadata.update(block_index=block_index, page_number=block.page_number, section_index=section_index)
            sections.append(section)

    chunks = text_splitter.split_documents(sections)
    if not chunks:
        raise ValueError("文档没有可切分的正文")

    for chunk_index, chunk in enumerate(chunks):
        chunk.metadata["chunk_index"] = chunk_index

    return chunks


def split_parent_child_document(
    document: ParsedDocument,
    *,
    content_format: Literal["text", "markdown"],
    parent_chunk_size: int,
    chunk_size: int,
    chunk_overlap: int,
    version_id: UUID | None = None,
) -> tuple[list[Document], list[Document]]:
    """返回父片段和子片段，长度单位为字符。"""
    if not 0 < chunk_size <= parent_chunk_size:
        raise ValueError("子片段长度必须大于零，且不能超过父片段长度")
    if not 0 <= chunk_overlap < chunk_size:
        raise ValueError("重叠长度必须大于等于零，且小于子片段长度")

    parents = split_document(
        document, content_format=content_format, chunk_size=parent_chunk_size, chunk_overlap=0, heading_level=2
    )

    for index, parent in enumerate(parents):
        identity = f"parent:{index}:{sha256(parent.page_content.encode()).hexdigest()}"
        parent.metadata["parent_id"] = str(uuid5(version_id, identity) if version_id is not None else uuid4())
        parent.metadata["parent_index"] = index
        parent.metadata.pop("chunk_index", None)

    children = split_parent_chunks(parents, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
    return parents, children


def split_parent_chunks(parents: list[Document], *, chunk_size: int, chunk_overlap: int) -> list[Document]:
    """正常索引与恢复共用子片段切分，保留持久化的父编号。"""
    splitter = _text_splitter(chunk_size, chunk_overlap)
    children = splitter.split_documents(parents)
    for index, child in enumerate(children):
        child.metadata["chunk_index"] = index
    return children
