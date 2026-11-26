from uuid import UUID
from sqlalchemy.orm import Session
from app.models.product import Product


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
