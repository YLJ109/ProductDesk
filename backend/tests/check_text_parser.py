"""本地文本解析验证，不调用云端模型、MinerU 或向量库。"""

from langchain_core.documents import Document
from pydantic import ValidationError

from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.schemas import ParsedBlock, ParsedDocument
from app.modules.rag.text_parser import TextDocumentLoader, parse_text


def main() -> None:
    checked = 0

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    for text in ("产品说明：安装设备。", "# 手册\n\n    保留缩进\n\n- 第一步\n", "A\r\nB\tC\n", "emoji 😀 与中文"):
        result = parse_text(text.encode("utf-8"))
        check(result.blocks[0].text == text, "文本、换行和缩进原样保留")
        check(
            result.parser_version == "text-v1" and result.blocks[0].page_number is None,
            "解析器版本明确，普通文本不伪造页码",
        )
    check(parse_text("说明".encode("utf-8-sig")).blocks[0].text == "说明", "去除 UTF-8 BOM")
    for content in (b"", b" \t\r\n", b"\xef\xbb\xbf", b"\xff\xfe", b"a\x00b"):
        try:
            parse_text(content)
        except DocumentParseError:
            check(True, "拒绝空白、无效 UTF-8 或空字符内容")
        else:
            raise AssertionError("非法文本未拒绝")
    loader = TextDocumentLoader(b"manual")
    documents = loader.load()
    check(len(documents) == 1 and isinstance(documents[0], Document), "加载结果为 LangChain Document")
    check(documents[0].metadata == {"parser_version": "text-v1"}, "元数据不包含服务器路径或凭据")
    check(list(loader.lazy_load()) == documents, "标准 load 与 lazy_load 结果一致")
    result = parse_text(b"manual")
    check(ParsedDocument.model_validate_json(result.model_dump_json()) == result, "解析结果可进行 JSON 序列化往返")
    for action in (
        lambda: ParsedBlock(text="x", page_number=0),
        lambda: ParsedDocument(parser_version="text-v1", blocks=[]),
        lambda: ParsedBlock(text="x", unexpected=True),
    ):
        try:
            action()
        except ValidationError:
            check(True, "解析结果拒绝非法页码、空块列表或额外字段")
        else:
            raise AssertionError("非法解析结构未拒绝")
    print(f"文本解析验证通过：{checked} 项")


if __name__ == "__main__":
    main()
