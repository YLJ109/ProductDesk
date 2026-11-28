from app.common.exceptions.base import BusinessError


class MailDeliveryError(BusinessError):
    """邮件服务投递失败。"""


class FileStorageError(BusinessError):
    """文件存储读写失败。"""
