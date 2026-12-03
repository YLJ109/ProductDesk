"""真实内存SQL验证：关键字、统计、分页、租户范围和通配符。"""

from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.modules.auth.models.user import User
from app.modules.platform import repository as platform
from app.modules.products.models.product import Product
from app.modules.products.repositories import product as products


def test_platform_filter_before_count_and_pagination():
    engine = create_engine("sqlite://")
    User.__table__.create(engine)
    with Session(engine) as session:
        for number in range(25):
            session.add(User(email=f"match{number}@example.com", status="disabled"))
        session.add(User(email="other@example.com", status="active"))
        session.flush()
        total, rows = platform.list_platform_users(session, 2, 20, q="MATCH", status="disabled")
        assert total == 25 and len(rows) == 5
        assert all(row.status == "disabled" for row in rows)
        assert platform.list_platform_users(session, 1, 20, q="missing")[0] == 0
    engine.dispose()


def test_product_filter_literal_wildcards_and_workspace_scope():
    engine = create_engine("sqlite://")
    Product.__table__.create(engine)
    first, other = uuid4(), uuid4()
    with Session(engine) as session:
        for wid, sku, name in [
            (first, "A_1", "打印机100%"),
            (first, "A21", "打印机1000"),
            (other, "A_1", "打印机100%"),
        ]:
            session.add(Product(workspace_id=wid, sku=sku, name=name, status="active"))
        session.flush()
        assert products.count_products(session, workspace_id=first, q="%") == 1
        rows = products.list_products(session, workspace_id=first, offset=0, limit=1, q="a_1")
        assert len(rows) == 1 and rows[0].name == "打印机100%"
        assert products.count_products(session, workspace_id=first, q="打印机") == 2
        assert products.count_products(session, workspace_id=first, product_status="archived", q="打印机") == 0
    engine.dispose()
