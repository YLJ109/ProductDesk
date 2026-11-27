from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.exceptions import (
    ProductNotFoundError,
    ProductSkuConflictError,
    ProductVersionConflictError,
)
from app.repositories import product as product_repository
from app.schemas.product import (
    ProductArchive,
    ProductCreate,
    ProductListResponse,
    ProductRead,
    ProductUpdate,
)


def create_product(session: Session, data: ProductCreate) -> ProductRead:
    try:
        with session.begin():
            product = product_repository.create_product(
                session,
                sku=data.sku,
                name=data.name,
                description=data.description,
            )

            result = ProductRead.model_validate(product)  # 响应校验失败时回滚

    except IntegrityError as exc:
        original = exc.orig  # 数据库驱动的原始异常

        if isinstance(original, UniqueViolation) and original.diag.constraint_name == "products_sku_key":
            raise ProductSkuConflictError() from exc
        raise

    return result


def get_product_by_id(session: Session, product_id: UUID) -> ProductRead:
    product = product_repository.get_product_by_id(session, product_id)
    if product is None:
        raise ProductNotFoundError(f"产品 {product_id} 不存在")
    return ProductRead.model_validate(product)


def list_products(
    session: Session, *, page: int, page_size: int, product_status: str | None = None
) -> ProductListResponse:
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("页码必须大于等于 1，每页条数必须在 1～100 之间")

    if product_status not in (None, "active", "archived"):
        raise ValueError("产品状态必须是 active、archived 或 None")

    offset = (page - 1) * page_size

    products = product_repository.list_products(session, offset=offset, limit=page_size, product_status=product_status)

    total = product_repository.count_products(session, product_status=product_status)

    return ProductListResponse(
        items=[ProductRead.model_validate(product) for product in products], total=total, page=page, page_size=page_size
    )


def update_product(
    session: Session,
    product_id: UUID,
    data: ProductUpdate,
) -> ProductRead:
    try:
        with session.begin():
            product = product_repository.update_product(
                session,
                product_id=product_id,
                expected_version=data.version,
                sku=data.sku,
                name=data.name,
                description=data.description,
            )

            if product is None:
                existing = product_repository.get_product_by_id(
                    session,
                    product_id,
                )

                if existing is None:
                    raise ProductNotFoundError("产品不存在")

                raise ProductVersionConflictError("产品已被修改，请刷新后重新编辑")

            result = ProductRead.model_validate(product)  # 响应校验失败时回滚

    except IntegrityError as exc:
        original = exc.orig  # 数据库驱动的原始异常

        if isinstance(original, UniqueViolation) and original.diag.constraint_name == "products_sku_key":
            raise ProductSkuConflictError("产品编号已存在") from exc

        raise

    return result


def archive_product(
    session: Session,
    product_id: UUID,
    data: ProductArchive,
) -> ProductRead:
    with session.begin():
        product = product_repository.archive_product(
            session,
            product_id=product_id,
            expected_version=data.version,
        )

        if product is None:
            existing = product_repository.get_product_by_id(
                session,
                product_id,
            )

            if existing is None:
                raise ProductNotFoundError("产品不存在")

            if existing.version != data.version:
                raise ProductVersionConflictError("产品已被修改，请刷新后重新操作")

            if existing.status == "archived":
                product = existing
            else:
                raise ProductVersionConflictError("产品状态已变化，请刷新后重新操作")

        result = ProductRead.model_validate(product)

    return result
