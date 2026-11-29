"""上传校验验证：使用内存文件，不连接数据库、Redis 或邮件服务。"""

import codecs
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from app.common.utils import upload_validation as validation
from app.modules.knowledge.exceptions import UploadTooLargeError, UploadValidationError


def main() -> None:
    checked = 0

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def denied(action, error, label):
        try:
            action()
        except error:
            check(True, label)
        else:
            raise AssertionError(label)

    check(
        validation.normalize_upload_filename(r"C:\fakepath\安装指南.pdf") == "安装指南.pdf", "Windows 路径只保留文件名"
    )
    check(validation.normalize_upload_filename("资料/产品说明.md") == "产品说明.md", "其他系统路径只保留文件名")
    check(validation.normalize_upload_filename("  说明.txt  ") == "说明.txt", "去除文件名首尾空白")
    for name in (None, "", "   ", ".", "..", "/", "a" * 256, "bad\x00.txt", "bad\x7f.txt"):
        denied(
            lambda name=name: validation.normalize_upload_filename(name),
            UploadValidationError,
            "拒绝空白、特殊名称、超长名称或控制字符",
        )
    check(len(validation.normalize_upload_filename("a" * 251 + ".txt")) == 255, "文件名长度恰好 255 时允许")

    for name, suffix in (("说明.TXT", ".txt"), ("指南.Md", ".md"), ("手册.PDF", ".pdf")):
        check(validation.validate_upload_extension(name) == suffix, "支持的扩展名统一转为小写")
    for name in ("program.exe", "file.pdf.exe", "README", ".txt", "photo.png"):
        denied(
            lambda name=name: validation.validate_upload_extension(name),
            UploadValidationError,
            "不支持的扩展名或缺少扩展名被拒绝",
        )

    class TrackingFile(BytesIO):
        def __init__(self, content):
            super().__init__(content)
            self.read_sizes = []

        def read(self, size=-1):
            self.read_sizes.append(size)
            return super().read(size)

    settings = SimpleNamespace(max_upload_bytes=200_000)
    with patch.object(validation, "get_settings", return_value=settings):
        # 第一个 64 KiB 块只包含“中”字的第一个字节。
        content = b"a" * (64 * 1024 - 1) + "中文测试".encode("utf-8")
        source = TrackingFile(content)
        source.seek(10)
        validation.validate_text_upload(source)
        check(source.tell() == 0, "中文跨块校验成功，读取位置回到开头")
        check(
            len(source.read_sizes) >= 3 and all(size == 64 * 1024 for size in source.read_sizes),
            "按 64 KiB 分块读取，不一次读取整份文件",
        )
        check(source.read() == content and not source.closed, "校验不修改内容，也不关闭调用方文件")

        for content in ("# 安装指南\n正文".encode("utf-8"), codecs.BOM_UTF8 + "中文说明".encode("utf-8")):
            source = BytesIO(content)
            validation.validate_text_upload(source)
            check(source.tell() == 0, "兼容无 BOM 和带 BOM 的 UTF-8 文本")

        settings.max_upload_bytes = 6
        source = BytesIO("中文".encode("utf-8"))
        validation.validate_text_upload(source)
        check(source.tell() == 0, "按字节计数，恰好达到限制时允许")
        source = BytesIO("中文a".encode("utf-8"))
        denied(lambda: validation.validate_text_upload(source), UploadTooLargeError, "超过限制一个字节时拒绝")
        check(source.tell() == 0, "大小超限后仍重置读取位置")

        settings.max_upload_bytes = 200_000
        for content in (b"", b"abc\x00def", b"\xff", b"abc\xe4\xb8", "中文".encode("utf-16")):
            source = BytesIO(content)
            denied(
                lambda: validation.validate_text_upload(source),
                UploadValidationError,
                "拒绝空文件、空字节、非法 UTF-8 或截断字符",
            )
            check(source.tell() == 0, "内容校验失败后重置读取位置")

        class ReadFailure(BytesIO):
            def read(self, size=-1):
                if self.tell():
                    raise OSError("模拟读取中断")
                return super().read(size)

        source = ReadFailure(b"a" * 70_000)
        denied(lambda: validation.validate_text_upload(source), OSError, "IO 错误保留原类型，不误报成编码错误")
        check(source.tell() == 0, "读取中断后仍重置文件位置")

    print(f"上传校验验证通过：{checked} 项")


if __name__ == "__main__":
    main()
