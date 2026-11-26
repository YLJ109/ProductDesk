from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.repositories import product as product_repository
from uuid import UUID
from app.schemas.product import (
    ProductCreate,
    ProductListResponse,
    ProductRead,
    ProductUpdate,
    ProductArchive
)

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


def list_products(
        session:Session,
        *,
        page:int,
        page_size:int,
        product_status:str | None = None
) -> ProductListResponse:
    if page < 1 or not 1<= page_size <=100:
        raise ValueError("页码必须大于等于 1，每页条数必须在 1～100 之间")

    if product_status not in (None,"active","archived"):
        raise ValueError("产品状态必须是 active、archived 或 None")

    offset = (page - 1) * page_size

    products = product_repository.list_products(
        session,
        offset=offset,
        limit=page_size,
        product_status=product_status
    )

    total = product_repository.count_products(session,product_status=product_status)

    return ProductListResponse(
        items=[ProductRead.model_validate(product) for product in products],
        total=total,
        page=page,
        page_size=page_size
    )

class ProductVersionConflictError(Exception):
    pass

def update_product(
    session: Session,
    product_id: UUID,
    data: ProductUpdate,
) -> ProductRead:
    # 本函数拥有整个编辑事务。
    # 调用方应传入尚未开启事务的会话。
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
                # 未更新任何记录，需要区分不存在与版本过期。
                existing = product_repository.get_product_by_id(
                    session,
                    product_id,
                )

                if existing is None:
                    raise ProductNotFoundError("产品不存在")

                raise ProductVersionConflictError("产品已被修改，请刷新后重新编辑")

            # 在提交前构造响应；失败时整个事务回滚。
            result = ProductRead.model_validate(product)

    except IntegrityError as exc:
        # 编辑也可能将编号改成其他产品已使用的编号。
        original = exc.orig

        if (
            isinstance(original, UniqueViolation)
            and original.diag.constraint_name == "products_sku_key"
        ):
            raise ProductSkuConflictError("产品编号已存在") from exc

        # 其他数据库完整性错误继续抛出，不误报为编号重复。
        raise

    # 离开事务块且未发生异常，表示提交成功。
    return result

def archive_product(
    session: Session,
    product_id: UUID,
    data: ProductArchive,
) -> ProductRead:
    # Service 管理整个事务：成功提交，异常回滚。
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

        # 首次归档和已归档分支都要构造响应；转换失败仍可回滚。
        result = ProductRead.model_validate(product)

    # 已退出事务块，提交成功后才返回。
    return result