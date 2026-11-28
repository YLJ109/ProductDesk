from app.common.exceptions.base import BusinessError


class KnowledgeBaseNotFoundError(BusinessError):
    """知识库不存在，或不属于当前工作空间。"""


class JobNotFoundError(BusinessError):
    """任务不存在或当前用户无权查看。"""


class UploadValidationError(BusinessError):
    """上传文件不符合要求，例如空文件或不支持的格式。"""


class UploadTooLargeError(BusinessError):
    """实际读取的文件大小超过上传限制。"""
