"""手动云端冒烟检查：会将指定 PDF 发送到 MinerU，不写数据库。"""

import argparse
from pathlib import Path

from app.core.config import get_settings
from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.parser import parse_document


def main() -> None:
    parser = argparse.ArgumentParser(description="将指定 PDF 上传到 MinerU，验证真实解析，不打印正文")
    parser.add_argument("file", type=Path, help="用于验证的 PDF 文件路径")
    args = parser.parse_args()
    if args.file.suffix.lower() != ".pdf":
        parser.error("请选择 PDF 文件")

    try:
        with args.file.open("rb") as source:
            content = source.read(get_settings().max_upload_bytes + 1)  # 受限读取，避免整份超大文件进入内存
    except OSError:
        parser.exit(1, "文件读取失败，请检查路径和权限\n")

    if not content or len(content) > get_settings().max_upload_bytes:
        parser.error("文件为空或超过上传大小限制")

    try:
        result = parse_document(args.file.name, content)
    except DocumentParseError as error:
        parser.exit(1, f"解析失败：{error}\n")

    characters = sum(len(block.text) for block in result.blocks)
    print(f"解析成功：{result.parser_version}，文本块 {len(result.blocks)} 个，正文 {characters} 字符")
    print("本次仅验证 MinerU 解析，未验证队列消费、数据库保存或前端展示")


if __name__ == "__main__":
    main()
