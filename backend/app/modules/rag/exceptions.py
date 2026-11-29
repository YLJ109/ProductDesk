from app.common.exceptions.base import BusinessError  # 共享业务异常基类


class DocumentParseError(BusinessError):
    """文档内容无法解析。"""
