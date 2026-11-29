import hashlib  # 计算文件内容的 SHA-256 摘要
import re
from dataclasses import dataclass  # 定义保存结果的数据结构
from typing import BinaryIO  # 二进制文件对象
from uuid import (  # 编号类型、随机编号生成
    UUID,
    uuid4,  # 生成随机存储编号
)

from app.core.config import get_settings
from app.integrations.exceptions import FileStorageError
from app.modules.knowledge.exceptions import UploadTooLargeError, UploadValidationError


@dataclass(frozen=True)
class StoredFile:
    """文件保存成功后的结果。"""

    object_key: str  # 相对存储根目录的标识，不是服务器绝对路径
    content_hash: str  # 文件内容摘要
    size_bytes: int  # 实际保存的字节数


def save_upload(source: BinaryIO) -> StoredFile:
    """分块保存文件，超过限制或写入失败时清理未完成文件。"""

    settings = get_settings()
    object_key = f"documents/{uuid4().hex}/source"  # 随机路径，不使用用户文件名
    target = settings.storage_root / object_key  # 文件的完整存储路径

    digest = hashlib.sha256()  # 创建摘要计算器
    size_bytes = 0
    created = False  # 只清理本次成功创建的文件，避免误删已有文件

    try:
        target.parent.mkdir(parents=True, exist_ok=True)  # 自动创建目录
        source.seek(0)  # 从文件开头读取

        with target.open("xb") as output:  # x：只创建新文件，已存在时拒绝覆盖
            created = True

            while True:
                chunk = source.read(64 * 1024)  # 每次读取 64 KiB，避免整份文件进入内存

                if not chunk:
                    break  # 没有更多内容，读取结束

                size_bytes += len(chunk)  # 累计实际读取的字节数

                if size_bytes > settings.max_upload_bytes:
                    raise UploadTooLargeError("文件超过上传大小限制")

                output.write(chunk)  # 将当前数据块写入磁盘
                digest.update(chunk)  # 同时更新内容摘要

            if size_bytes == 0:
                raise UploadValidationError("不能上传空文件")

        return StoredFile(
            object_key=object_key,
            content_hash=digest.hexdigest(),  # 转成 64 个字符的十六进制摘要
            size_bytes=size_bytes,
        )

    except Exception as error:
        if created:
            try:
                target.unlink(missing_ok=True)  # 删除本次产生的未完成文件
            except OSError:
                raise FileStorageError("上传失败，未完成文件清理失败") from error

        if isinstance(error, (UploadTooLargeError, UploadValidationError)):
            raise  # 保留明确的上传错误类型

        if isinstance(error, OSError):
            raise FileStorageError("文件保存失败，请稍后重试") from error

        raise  # 未知程序错误继续抛出，不伪装成上传格式错误


def delete_upload(object_key: str) -> None:
    """删除指定上传文件，用于上传失败后的补偿清理。"""

    # 只接受后端生成的 documents/随机编号/source 格式。
    if re.fullmatch(r"documents/[0-9a-f]{32}/source", object_key) is None:
        raise FileStorageError("文件存储标识无效")

    try:
        root = get_settings().storage_root.resolve()  # 存储根目录
        target = (root / object_key).resolve()  # 文件的实际路径

        if not target.is_relative_to(root):
            raise FileStorageError("文件路径超出存储目录")

        target.unlink(missing_ok=True)  # 文件已不存在时，也视为清理完成

    except OSError as error:
        raise FileStorageError("上传文件清理失败") from error


def read_upload(object_key: str) -> bytes:
    """读取指定上传文件，用于解析和预览。"""
    if re.fullmatch(r"documents/[0-9a-f]{32}/source", object_key) is None:
        raise FileStorageError("文件存储标识无效")
    settings = get_settings()

    try:
        root = settings.storage_root.resolve()
        target = (root / object_key).resolve()

        if not target.is_relative_to(root):
            raise FileStorageError("文件路径超出存储目录")

        if not target.is_file():
            raise FileStorageError("源文件不存在或不是普通文件")

        with target.open("rb") as source:
            content = source.read(settings.max_upload_bytes + 1)

        if len(content) > settings.max_upload_bytes:
            raise FileStorageError("文件超过上传大小限制")

        if not content:
            raise FileStorageError("文件内容为空")

        return content

    except OSError as exc:
        raise FileStorageError("文件读取失败") from exc


def save_parsed_content(document_version_id: UUID, content: bytes) -> str:
    """保存解析正文，每次执行使用独立文件。"""
    settings = get_settings()
    if len(content) > settings.max_parsed_bytes:
        raise FileStorageError("处理产物超过大小限制")
    if not content:
        raise FileStorageError("处理产物不能为空")

    object_key = f"parsed/{document_version_id.hex}/{uuid4().hex}.json"  # 每次执行生成独立文件
    created = False  # 只清理本次创建的文件

    try:
        root = settings.storage_root.resolve()
        target = (root / object_key).resolve()

        if not target.is_relative_to(root):
            raise FileStorageError("处理产物路径超出存储目录")

        target.parent.mkdir(parents=True, exist_ok=True)

        with target.open("xb") as output:  # 文件已存在时拒绝覆盖
            created = True
            output.write(content)

        return object_key  # 文件关闭且写入完成后才返回

    except OSError as exc:
        if created:
            try:
                target.unlink(missing_ok=True)  # 写入失败时清理残缺文件
            except OSError:
                raise FileStorageError("处理产物保存失败，残缺文件清理失败") from exc

        raise FileStorageError("处理产物保存失败") from exc


def delete_parsed_content(object_key: str) -> None:
    """仅清理解析正文，文件不存在时忽略。"""
    if re.fullmatch(r"parsed/[0-9a-f]{32}/[0-9a-f]{32}\.json", object_key) is None:
        raise FileStorageError("处理产物存储标识无效")

    try:
        root = get_settings().storage_root.resolve()
        target = (root / object_key).resolve()  # 获取实际文件路径

        if not target.is_relative_to(root):
            raise FileStorageError("处理产物路径超出存储目录")

        target.unlink(missing_ok=True)  # 重复清理不会报错

    except OSError as exc:
        raise FileStorageError("处理产物清理失败") from exc


def read_parsed_content(object_key: str) -> bytes:
    """按大小上限读取解析正文，不接受任意文件路径。"""
    if re.fullmatch(r"parsed/[0-9a-f]{32}/[0-9a-f]{32}\.json", object_key) is None:
        raise FileStorageError("处理产物存储标识无效")

    settings = get_settings()

    try:
        root = settings.storage_root.resolve()  # 存储根目录
        target = (root / object_key).resolve()  # 处理产物的实际路径

        if not target.is_relative_to(root):
            raise FileStorageError("处理产物路径超出存储目录")

        if not target.is_file():
            raise FileStorageError("处理产物不存在或不是普通文件")

        with target.open("rb") as source:
            content = source.read(settings.max_parsed_bytes + 1)  # 多读一个字节，判断是否超限

        if len(content) > settings.max_parsed_bytes:
            raise FileStorageError("处理产物超过读取大小限制")

        if not content:
            raise FileStorageError("处理产物为空")

        return content

    except OSError:
        raise FileStorageError("处理产物读取失败") from None
