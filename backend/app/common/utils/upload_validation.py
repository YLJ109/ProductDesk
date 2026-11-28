import codecs  # 分块解码文本，处理跨数据块的中文字符
from pathlib import PurePosixPath
from typing import BinaryIO  # 二进制文件对象

from app.core.config import get_settings
from app.modules.knowledge.exceptions import UploadTooLargeError
from app.modules.knowledge.exceptions import UploadValidationError
from pypdf import PdfReader  # 读取 PDF 结构和页数
from pypdf.errors import PyPdfError  # PDF 解析异常


def normalize_upload_filename(filename: str | None) -> str:

    if not filename:
        raise UploadValidationError("文件名不能为空")

    name = PurePosixPath(filename.replace("\\", "/")).name.strip()

    if name in ("",".",".."):
        raise UploadValidationError("文件名无效")

    if len(name) > 255:
        raise UploadValidationError("文件名过长,不能超过255个字符")

    if any(ord(char)<32 or ord(char)==127 for char in name):
        raise UploadValidationError("文件名包含无效字符")

    return name

def validate_upload_extension(filename: str) -> str:
    """检查整理后的文件名，返回小写扩展名。"""

    suffix = PurePosixPath(filename).suffix.lower()  # .PDF 转为 .pdf

    if suffix not in {".txt", ".md", ".pdf"}:
        raise UploadValidationError("仅支持 TXT、Markdown 和 PDF 文件")

    return suffix

def validate_text_upload(source: BinaryIO) -> None:
    """检查 TXT、Markdown 是否为非空 UTF-8 文本，不保存文件。"""

    limit = get_settings().max_upload_bytes  # 最大字节数
    decoder = codecs.getincrementaldecoder("utf-8-sig")(errors="strict")
    size_bytes = 0

    try:
        source.seek(0)  # 从文件开头检查

        while True:
            chunk = source.read(64 * 1024)  # 每次读取 64 KiB

            if not chunk:
                break

            size_bytes += len(chunk)

            if size_bytes > limit:
                raise UploadTooLargeError("文件超过上传大小限制")

            if b"\x00" in chunk:
                raise UploadValidationError("文本文件不能包含空字节")

            decoder.decode(chunk, final=False)  # 校验当前块，保留尚未完整的字符

        decoder.decode(b"", final=True)  # 检查文件结尾是否存在不完整字符

        if size_bytes == 0:
            raise UploadValidationError("不能上传空文件")

    except UnicodeDecodeError:
        raise UploadValidationError("文本文件必须使用 UTF-8 编码，请转换后上传") from None

    finally:
        source.seek(0)  # 检查结束后回到开头，供后续保存使用

def validate_pdf_upload(source: BinaryIO) -> int:
    """检查 PDF 大小、结构和页数，返回总页数。"""

    settings = get_settings()

    try:
        source.seek(0, 2)  # 移动到文件末尾，2 表示以末尾为参照
        size_bytes = source.tell()  # 当前所在位置，也就是文件字节数

        if size_bytes == 0:
            raise UploadValidationError("不能上传空文件")

        if size_bytes > settings.max_upload_bytes:
            raise UploadTooLargeError("文件超过上传大小限制")

        source.seek(0)

        if source.read(5) != b"%PDF-":  # 项目要求文件以 PDF 标识开头
            raise UploadValidationError("文件内容不是有效的 PDF")

        source.seek(0)
        reader = PdfReader(source, strict=True)  # 严格检查 PDF 结构

        if reader.is_encrypted:
            raise UploadValidationError("暂不支持加密 PDF，请解密后上传")

        page_count = len(reader.pages)  # PDF 总页数

        if page_count == 0:
            raise UploadValidationError("PDF 不能为空白页数文件")

        if page_count > settings.max_pdf_pages:
            raise UploadValidationError(
                f"PDF 页数不能超过 {settings.max_pdf_pages} 页"
            )

        return page_count

    except PyPdfError:
        raise UploadValidationError(
            "PDF 文件损坏或结构不受支持，请重新导出后上传"
        ) from None

    finally:
        source.seek(0)  # 恢复到开头，后续保存时才能读取完整文件