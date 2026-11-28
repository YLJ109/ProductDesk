from app.common.exceptions.base import BusinessError


class ProductSkuConflictError(BusinessError):
    """产品编号已经存在。"""


class ProductNotFoundError(BusinessError):
    """产品不存在。"""


class ProductVersionConflictError(BusinessError):
    """产品版本已经变化，拒绝覆盖旧数据。"""
