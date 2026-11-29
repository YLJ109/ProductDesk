from app.common.exceptions.base import BusinessError


class KnowledgeBaseNotFoundError(BusinessError):
    """知识库不存在，或不属于当前工作空间。"""


class JobNotFoundError(BusinessError):
    """任务不存在或当前用户无权查看。"""


class UploadValidationError(BusinessError):
    """上传文件不符合要求，例如空文件或不支持的格式。"""


class UploadTooLargeError(BusinessError):
    """实际读取的文件大小超过上传限制。"""


class DocumentNotFoundError(BusinessError):
    """文档或版本不存在，或不在当前用户可访问的范围内。"""


class DocumentPreviewNotReadyError(BusinessError):
    """文档版本尚无可供预览的解析结果。"""


class JobRetryConflictError(BusinessError):
    """任务或版本状态已变化，当前不能重试。"""
