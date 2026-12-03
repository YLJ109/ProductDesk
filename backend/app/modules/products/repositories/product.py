from uuid import UUID

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.common.query import text_filter
from app.modules.products.models.product import Product


def _product_filters(workspace_id: UUID, product_status: str | None = None, q: str = "") -> list:
    """列表与总数共用同一组空间、状态条件。"""
    conditions = [Product.workspace_id == workspace_id, text_filter(q, Product.name, Product.sku)]
    if product_status is not None:
        conditions.append(Product.status == product_status)
    return conditions


def create_product(session: Session, *, workspace_id: UUID, sku: str, name: str, description: str | None) -> Product:
    # 新产品必须明确属于哪个空间。
    product = Product(workspace_id=workspace_id, sku=sku, name=name, description=description)

    session.add(product)
    session.flush()  # 写入当前事务，尚未提交。

    return product


def get_product_by_id(session: Session, product_id: UUID, *, workspace_id: UUID) -> Product | None:
    # 不能仅凭产品编号查询，避免拿到其他空间的产品。
    statement = select(Product).where(Product.id == product_id, Product.workspace_id == workspace_id)

    return session.scalar(statement)


def list_products(
    session: Session, *, workspace_id: UUID, offset: int, limit: int, product_status: str | None = None, q: str = ""
) -> list[Product]:
    # 列表只包含指定空间的产品。
    statement = select(Product).where(*_product_filters(workspace_id, product_status, q))

    # 最新创建的排前面；offset 跳过记录，limit 限制返回数量。
    statement = statement.order_by(Product.created_at.desc(), Product.id.desc()).offset(offset).limit(limit)

    return list(session.scalars(statement).all())


def count_products(session: Session, *, workspace_id: UUID, product_status: str | None = None, q: str = "") -> int:
    # 分页总数必须与列表使用相同的空间和状态条件。
    statement = select(func.count(Product.id)).where(*_product_filters(workspace_id, product_status, q))

    return session.execute(statement).scalar_one()


def update_product(
    session: Session,
    *,
    workspace_id: UUID,
    product_id: UUID,
    expected_version: int,
    sku: str,
    name: str,
    description: str | None,
) -> Product | None:
    statement = (
        update(Product)
        # 三个条件必须同时成立，才允许更新。
        .where(Product.workspace_id == workspace_id, Product.id == product_id, Product.version == expected_version)
        .values(sku=sku, name=name, description=description, version=Product.version + 1, updated_at=func.now())
        .returning(Product)  # 返回修改后的产品。
    )

    # 如果会话中已加载过该产品，用数据库返回的新值刷新它。
    result = session.execute(statement, execution_options={"populate_existing": True})
    return result.scalar_one_or_none()


def archive_product(session: Session, *, workspace_id: UUID, product_id: UUID, expected_version: int) -> Product | None:
    statement = (
        update(Product)
        .where(
            Product.workspace_id == workspace_id,  # 必须属于当前空间。
            Product.id == product_id,  # 必须是指定产品。
            Product.version == expected_version,  # 版本必须一致。
            Product.status == "active",  # 只更新当前启用的产品。
        )
        .values(status="archived", version=Product.version + 1, updated_at=func.now())
        .returning(Product)
    )

    result = session.execute(statement, execution_options={"populate_existing": True})
    return result.scalar_one_or_none()


def search_products(session: Session, *, workspace_id: UUID, keyword: str, limit: int) -> list[Product]:
    """按名称或 SKU 搜索当前空间的产品，包含已归档产品。"""
    statement = select(Product).where(
        Product.workspace_id == workspace_id,
        or_(Product.name.icontains(keyword, autoescape=True), Product.sku.icontains(keyword, autoescape=True)),
    )
    statement = statement.order_by(Product.name.asc(), Product.id.asc()).limit(limit)
    return list(session.scalars(statement).all())
