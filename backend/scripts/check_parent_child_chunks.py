"""验证父子切分，不连接数据库或调用模型。"""

from uuid import UUID

from app.modules.rag.schemas import ParsedBlock, ParsedDocument


def main() -> None:
    from app.modules.rag.chunker import split_parent_child_document

    text = "# 产品手册\n\n## 上传\n" + "选择文件后点击上传，等待解析完成。" * 80
    text += "\n\n## 重试\n" + "解析失败后可以重新提交任务。" * 80
    parsed = ParsedDocument(parser_version="test", blocks=[ParsedBlock(text=text, page_number=3)])
    parents, children = split_parent_child_document(
        parsed, content_format="markdown", parent_chunk_size=500, chunk_size=120, chunk_overlap=20,
    )
    assert len(parents) > 2 and len(children) > len(parents), "长章节应继续拆分父片段和子片段"
    parent_map = {parent.metadata["parent_id"]: parent for parent in parents}
    assert len(parent_map) == len(parents), "父片段编号重复"
    assert {child.metadata["parent_id"] for child in children} == set(parent_map), "父子关联不完整"
    for index, parent in enumerate(parents):
        UUID(parent.metadata["parent_id"])
        assert parent.metadata["parent_index"] == index, "父片段顺序不连续"
        assert len(parent.page_content) <= 500, "父片段超过长度限制"
        assert parent.metadata["heading_1"] == "产品手册", "父片段丢失标题"
    for index, child in enumerate(children):
        parent = parent_map[child.metadata["parent_id"]]
        assert child.page_content in parent.page_content, "子正文不属于关联的父片段"
        assert len(child.page_content) <= 120, "子片段超过长度限制"
        assert child.metadata["chunk_index"] == index, "子片段编号不连续"
        assert child.metadata["page_number"] == 3, "页码丢失"
        start = child.metadata["start_index"]
        assert parent.page_content[start:start + len(child.page_content)] == child.page_content, "父片段内偏移错误"
    print(f"通过：{len(parents)} 个父片段、{len(children)} 个子片段；长度、关联、标题、页码和偏移正确")

    plain = ParsedDocument(parser_version="test", blocks=[ParsedBlock(text="普通文本，没有标题。")])
    plain_parents, plain_children = split_parent_child_document(
        plain, content_format="text", parent_chunk_size=500, chunk_size=120, chunk_overlap=20,
    )
    assert len(plain_parents) == len(plain_children) == 1, "普通短文本应保留为一个片段"
    assert plain_children[0].metadata["page_number"] is None, "未知页码不能虚构"
    try:
        split_parent_child_document(
            plain, content_format="text", parent_chunk_size=100, chunk_size=120, chunk_overlap=20,
        )
    except ValueError:
        pass
    else:
        raise AssertionError("子片段长度超过父片段时应拒绝")
    print("通过：普通文本、未知页码和错误长度配置")

    nested = "## E104 故障处理\n### 原因\n电源连接异常。\n### 处理步骤\n断电并检查接线。"
    nested += "\n### 注意事项\n禁止带电拆卸。\n## E105 故障处理\n检查温度。"
    parsed = ParsedDocument(parser_version="test", blocks=[ParsedBlock(text=nested)])
    parents, children = split_parent_child_document(
        parsed, content_format="markdown", parent_chunk_size=3000, chunk_size=30, chunk_overlap=5,
    )
    assert len(parents) == 2, "同一二级章节的小标题应保留在同一个父片段中"
    matched = next(child for child in children if "检查接线" in child.page_content)
    parent = next(parent for parent in parents if parent.metadata["parent_id"] == matched.metadata["parent_id"])
    assert "电源连接异常" in parent.page_content and "禁止带电拆卸" in parent.page_content, "父正文丢失上下文"
    assert "E105" not in parent.page_content, "不同二级章节不能混在一起"
    assert parent.metadata["heading_2"] == "E104 故障处理", "父章节标题错误"
    print("通过：命中处理步骤后取回原因和注意事项，不混入下一章节")

    fenced = "## 示例\n```markdown\n## 代码中的标题\n```\n### 解释\n这是同一章节。"
    parsed = ParsedDocument(parser_version="test", blocks=[ParsedBlock(text=fenced)])
    parents, _ = split_parent_child_document(
        parsed, content_format="markdown", parent_chunk_size=3000, chunk_size=100, chunk_overlap=10,
    )
    assert len(parents) == 1 and "代码中的标题" in parents[0].page_content, "代码围栏中的标题不能拆成章节"
    print("通过：代码围栏中的标题保持为正文")


if __name__ == "__main__":
    main()
