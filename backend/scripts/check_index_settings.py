"""验证父子切分配置，不连接数据库或调用模型。"""

from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.modules.rag.chunker import split_parent_child_document
from app.modules.rag.schemas import ParsedBlock, ParsedDocument


def main() -> None:
    settings = get_settings()
    assert "parent_chunk_size" in Settings.model_fields, "尚未保存 parent_chunk_size 配置字段"
    document = ParsedDocument(
        parser_version="test", blocks=[ParsedBlock(text="# 上传说明\n" + "选择文件并上传。" * 1200)]
    )
    parents, children = split_parent_child_document(
        document,
        content_format="markdown",
        parent_chunk_size=settings.parent_chunk_size,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    assert all(len(parent.page_content) <= settings.parent_chunk_size for parent in parents)
    assert all(len(child.page_content) <= settings.chunk_size for child in children)
    print(
        f"通过：父长度 {settings.parent_chunk_size}，子长度 {settings.chunk_size}，重叠 {settings.chunk_overlap}，单位为字符"
    )
    for overrides in [
        {"parent_chunk_size": 100, "chunk_size": 200, "chunk_overlap": 20},
        {"parent_chunk_size": 500, "chunk_size": 100, "chunk_overlap": 100},
    ]:
        values = settings.model_dump()
        values.update(overrides)
        try:
            Settings.model_validate(values)
        except ValidationError:
            pass
        else:
            raise AssertionError("无效的父子长度或重叠配置未被拒绝")
    print("通过：父片段过短和重叠过大的配置均被拒绝")


if __name__ == "__main__":
    main()
