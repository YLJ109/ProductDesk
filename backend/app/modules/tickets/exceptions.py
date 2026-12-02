from app.common.exceptions.base import BusinessError


class TicketDraftNotFoundError(BusinessError):
    """草稿不存在或当前用户无权操作。"""


class TicketDraftConflictError(BusinessError):
    """草稿过期、版本变化或状态不允许当前操作。"""
