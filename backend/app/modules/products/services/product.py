from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.products.exceptions import ProductNotFoundError, ProductSkuConflictError, ProductVersionConflictError
from app.modules.products.repositories import product as product_repository
from app.modules.products.schemas.product import (
    ProductArchive,
    ProductCreate,
    ProductListResponse,
    ProductRead,
    ProductUpdate,
)
from app.modules.workspaces.services import workspace as workspace_service  # 空间成员与管理权限检查


def create_product(session: Session, data: ProductCreate, *, workspace_id: UUID, user_id: UUID) -> ProductRead:
    try:
        with session.begin():
            # 创建产品前，要求当前用户是空间所有者或管理员。
            workspace_service.require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
            product = product_repository.create_product(
                session, workspace_id=workspace_id, sku=data.sku, name=data.name, description=data.description
            )
            result = ProductRead.model_validate(product)  # 响应校验失败时回滚。

    except IntegrityError as exc:
        original = exc.orig
        if isinstance(original, UniqueViolation) and original.diag.constraint_name == "uq_products_workspace_sku":
            raise ProductSkuConflictError("当前空间内产品编号已存在") from exc
        raise  # 其他数据库错误不伪装成编号冲突。

    return result


def get_product_by_id(session: Session, product_id: UUID, *, workspace_id: UUID, user_id: UUID) -> ProductRead:
    with session.begin():
        # 有效成员可以读取产品；查询必须同时限定空间和产品编号。
        workspace_service.require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
        product = product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id)
        if product is None:
            raise ProductNotFoundError("产品不存在")
        result = ProductRead.model_validate(product)
    return result


def list_products(
    session: Session, *, workspace_id: UUID, user_id: UUID, page: int, page_size: int, product_status: str | None = None
) -> ProductListResponse:
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("页码必须大于等于 1，每页条数必须在 1～100 之间")
    if product_status not in (None, "active", "archived"):
        raise ValueError("产品状态必须是 active、archived 或 None")

    with session.begin():
        workspace_service.require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
        offset = (page - 1) * page_size  # 当前页之前需要跳过的记录数。
        # 列表和总数使用相同的空间、状态条件。
        products = product_repository.list_products(
            session, workspace_id=workspace_id, offset=offset, limit=page_size, product_status=product_status
        )
        total = product_repository.count_products(session, workspace_id=workspace_id, product_status=product_status)
        result = ProductListResponse(
            items=[ProductRead.model_validate(product) for product in products],
            total=total,
            page=page,
            page_size=page_size,
        )
    return result


def update_product(
    session: Session, product_id: UUID, data: ProductUpdate, *, workspace_id: UUID, user_id: UUID
) -> ProductRead:
    try:
        with session.begin():
            workspace_service.require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
            product = product_repository.update_product(
                session,
                workspace_id=workspace_id,
                product_id=product_id,
                expected_version=data.version,
                sku=data.sku,
                name=data.name,
                description=data.description,
            )

            if product is None:
                # 未命中时只查询当前空间，不泄露其他空间的产品。
                existing = product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id)
                if existing is None:
                    raise ProductNotFoundError("产品不存在")
                raise ProductVersionConflictError("产品已被修改，请刷新后重新编辑")

            result = ProductRead.model_validate(product)

    except IntegrityError as exc:
        original = exc.orig
        if isinstance(original, UniqueViolation) and original.diag.constraint_name == "uq_products_workspace_sku":
            raise ProductSkuConflictError("当前空间内产品编号已存在") from exc
        raise

    return result


def archive_product(
    session: Session, product_id: UUID, data: ProductArchive, *, workspace_id: UUID, user_id: UUID
) -> ProductRead:
    with session.begin():
        workspace_service.require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
        product = product_repository.archive_product(
            session, workspace_id=workspace_id, product_id=product_id, expected_version=data.version
        )

        if product is None:
            existing = product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id)
            if existing is None:
                raise ProductNotFoundError("产品不存在")

            # 先检查版本，防止过期请求被当作成功的重复归档。
            if existing.version != data.version:
                raise ProductVersionConflictError("产品已被修改，请刷新后重新操作")

            if existing.status == "archived":
                product = existing
            else:
                raise ProductVersionConflictError("产品状态已变化，请刷新后重新操作")

        result = ProductRead.model_validate(product)
    return result
