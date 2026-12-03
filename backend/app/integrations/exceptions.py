from app.common.exceptions.base import BusinessError


class MailDeliveryError(BusinessError):
    """邮件服务投递失败。"""


class FileStorageError(BusinessError):
    """文件存储读写失败。"""


class StoredFileTooLargeError(FileStorageError):
    """实际输入超过存储层字节限制。"""


class EmptyStoredFileError(FileStorageError):
    """存储层拒绝空输入。"""
