from uuid import UUID
from sqlalchemy.orm import Session
from app.models.product import Product
from sqlalchemy import func, select, update

def create_product(
        session: Session,
        *,
        sku: str,
        name: str,
        description: str | None,
) -> Product:
    # 创建 ORM 对象，此时还没有执行 INSERT（插入）语句。
    product = Product(
        sku=sku,
        name=name,
        description=description,
    )

    # 将对象加入当前会话，标记为待插入。
    session.add(product)

    # flush（刷新）：把当前会话的待处理变更发送到数据库。
    # 此时会执行 INSERT、检查数据库约束，并获取生成的字段值。
    # 但事务尚未提交，调用方仍然可以回滚。
    session.flush()

    return product


def get_product_by_id(
        session: Session,
        product_id: UUID
) -> Product | None:
    return session.get(Product, product_id)

def list_products(
        session: Session,
        *,
        offset:int,
        limit:int,
        product_status:str | None = None
) -> list[Product]:
    statement = select(Product)

    if product_status is not None:
        statement = statement.where(Product.status == product_status)

    statement = (
        statement
        .order_by(Product.created_at.desc(),Product.id.desc())
        .offset(offset)
        .limit(limit)
    )


    return list(session.scalars(statement).all())

def count_products(session:Session,*,product_status:str | None = None) -> int:
    statement = select(func.count(Product.id)).select_from(Product)

    if product_status is not None:
        statement = statement.where(Product.status == product_status)

    return session.execute(statement).scalar_one()

def update_product(
        session:Session,
        *,
        product_id: UUID,
        expected_version:int,

        sku:str,
        name:str,
        description:str | None,
) -> Product | None:
    statement = (
        update(Product)
        .where(Product.id == product_id,
                              Product.version == expected_version).values(sku=sku,
             name=name,
             description=description,
             version = Product.version+1,
             updated_at=func.now())
        .returning(Product)
    )
    result = session.execute(
        statement,
        execution_options={"populate_existing":True})
    return result.scalar_one_or_none()


def archive_product(
        session:Session,
        *,
        product_id:UUID,
        expected_version:int,
) -> Product | None:
    statement = (
        update(Product)
        .where(
            Product.id == product_id,
            Product.version == expected_version,
            # active（启用）：只有正在使用的产品才能归档。
            Product.status == "active",
        )
        .values(
            # archived（已归档）：这是更新后的目标状态。
            status="archived",
            version=Product.version + 1,
            updated_at=func.now(),
        )
        .returning(Product)
    )
    result = session.execute(
        statement,
        execution_options={"populate_existing":True}
        )
    return result.scalar_one_or_none()