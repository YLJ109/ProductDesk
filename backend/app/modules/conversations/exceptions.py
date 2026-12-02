from app.common.exceptions.base import BusinessError


class ConversationNotFoundError(BusinessError):
    """对话不存在，或当前用户无权访问。"""


class ConversationConflictError(BusinessError):
    """对话正在生成，或重复请求的内容不一致。"""
