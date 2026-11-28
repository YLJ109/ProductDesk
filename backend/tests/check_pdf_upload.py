"""PDF 入站校验：在内存中生成样本，不调用 MinerU 或数据库。"""

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from pypdf import PdfWriter

from app.modules.knowledge.exceptions import UploadTooLargeError
from app.modules.knowledge.exceptions import UploadValidationError
from app.common.utils import upload_validation as validation


def make_pdf(pages: int, *, encrypted: bool = False) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=100, height=100)
    if encrypted:
        writer.encrypt("test-only-password")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def main() -> None:
    checked = 0

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def reject(content: bytes, error: type[Exception], label: str) -> None:
        source = BytesIO(content)
        source.seek(min(10, len(content)))
        try:
            validation.validate_pdf_upload(source)
        except error:
            check(True, label)
        else:
            raise AssertionError(label)
        check(source.tell() == 0 and not source.closed, "失败后恢复读取位置，保留文件打开状态")

    settings = SimpleNamespace(max_upload_bytes=1_000_000, max_pdf_pages=2)
    with patch.object(validation, "get_settings", return_value=settings):
        content = make_pdf(2)
        source = BytesIO(content)
        source.seek(20)
        check(validation.validate_pdf_upload(source) == 2, "返回准确页数，恰好达到页数上限时允许")
        check(source.tell() == 0 and not source.closed, "成功后恢复读取位置，保留文件打开状态")
        check(source.read() == content, "校验不修改 PDF 内容")

        settings.max_upload_bytes = len(content)
        check(validation.validate_pdf_upload(BytesIO(content)) == 2, "恰好达到字节上限时允许")
        settings.max_upload_bytes -= 1
        reject(content, UploadTooLargeError, "超过字节上限时拒绝")
        settings.max_upload_bytes = 1_000_000

        reject(make_pdf(3), UploadValidationError, "超过页数上限时拒绝")
        reject(make_pdf(0), UploadValidationError, "零页 PDF 被拒绝")
        reject(make_pdf(1, encrypted=True), UploadValidationError, "加密 PDF 被拒绝")
        reject(b"", UploadValidationError, "空文件被拒绝")
        reject(b"plain text renamed as PDF", UploadValidationError, "改扩展名的普通文本被拒绝")
        reject(b"%PDF-1.7\ninvalid structure\n%%EOF", UploadValidationError, "只有 PDF 标识但结构无效时拒绝")
        reject(content[:len(content) // 2], UploadValidationError, "截断 PDF 被拒绝")

        class ReadFailure(BytesIO):
            def read(self, size: int = -1) -> bytes:
                raise OSError("模拟存储读取失败")

        source = ReadFailure(content)
        try:
            validation.validate_pdf_upload(source)
        except OSError:
            check(True, "读取故障保留 IO 异常，不误报为文件格式错误")
        else:
            raise AssertionError("读取故障应抛出 OSError")
        check(source.tell() == 0, "读取故障后恢复文件位置")

    print(f"PDF 上传校验验证通过：{checked} 项")


if __name__ == "__main__":
    main()
