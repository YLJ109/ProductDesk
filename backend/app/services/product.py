from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.repositories import product as product_repository
from app.schemas.product import ProductCreate,ProductRead
from uuid import UUID


class ProductSkuConflictError(Exception):
    pass

def create_product(
        session: Session,
        data:ProductCreate
) -> ProductRead:
    try:
        with session.begin():
            product = product_repository.create_product(
                session,
                sku=data.sku,
                name=data.name,
                description=data.description,
            )
            # 在提交前校验响应数据。
            # 若响应构造失败，异常会触发事务回滚，避免提交坏数据。
            result = ProductRead.model_validate(product)

    except IntegrityError as exc:
        # orig（original，原始异常）：
        # SQLAlchemy 包装的底层 psycopg 错误。
        original = exc.orig

        if (
            isinstance(original,UniqueViolation)
            and original.diag.constraint_name == "products_sku_key"
        ):
            raise ProductSkuConflictError() from exc
        raise

    # 执行到这里，事务已经成功提交。
    return result

class ProductNotFoundError(Exception):
    pass

def get_product_by_id(
        session:Session,
        product_id:UUID
) -> ProductRead:
    product = product_repository.get_product_by_id(
        session,
        product_id
    )
    if product is None:
        raise ProductNotFoundError(f"产品 {product_id} 不存在")
    return ProductRead.model_validate(product)