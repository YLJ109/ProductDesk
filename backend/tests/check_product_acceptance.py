"""产品接口阶段验收：真实 PostgreSQL，外层事务最终回滚。

在 backend 执行：uv run --with httpx python -m tests.check_product_acceptance
使用独立应用内客户端，不需要启动 Uvicorn，不修改演示数据。
"""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils.security import hash_password
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.main import app
from app.modules.auth.models.user import User
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.products.models.product import Product
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    prefix = f"ACCEPT-{uuid4().hex}"
    skus = [f"{prefix}-A", f"{prefix}-B"]
    checked = 0
    token = None
    workspace_id = uuid4()

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with engine.connect() as connection:
        outer = connection.begin()

        def isolated_db():
            # 每个请求仍使用独立 Session。Service 提交只释放保存点，
            # 最外层事务一直保留，最终将整轮验收数据一起回滚。
            with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                yield session

        previous_overrides = app.dependency_overrides.copy()
        app.dependency_overrides[get_db] = isolated_db
        try:
            with TestClient(app) as client:
                # 使用真实登录会话，不绕过新增的服务端身份或 CSRF 检查。
                user_id = uuid4()
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    with session.begin():
                        session.add(
                            User(
                                id=user_id,
                                email=f"product-check-{user_id.hex}@example.com",
                                password_hash=hash_password("Acceptance-2026!"),
                            )
                        )
                        session.flush()
                        session.add(Workspace(id=workspace_id, name="产品回归测试", owner_id=user_id, status="active"))
                        session.flush()
                        session.add(
                            Membership(workspace_id=workspace_id, user_id=user_id, role="owner", status="active")
                        )
                token = sessions_repository.create_session(
                    redis_client, user_id, 1, ttl_seconds=get_settings().session_ttl_seconds
                )
                client.cookies.set(get_settings().session_cookie_name, token, path=get_settings().cookie_path)
                stored = sessions_repository.get_session(redis_client, token)
                assert stored is not None
                client.headers.update({"Origin": get_settings().trusted_origins[0], "X-CSRF-Token": stored.csrf_token})
                base = f"/api/v1/workspaces/{workspace_id}/products"
                check(client.get("/health").status_code == 200, "health")
                initial = client.get(base).json()["total"]
                payload = {"sku": skus[0], "name": "Acceptance A", "description": None}
                response = client.post(base, json=payload)
                check(response.status_code == 201, "create product")
                product = response.json()
                product_id = product["id"]
                detail = f"{base}/{product_id}"
                check(product["version"] == 1 and product["status"] == "active", "database defaults")
                check(client.get(detail).json()["sku"] == skus[0], "detail after commit")
                check(client.post(base, json=payload).status_code == 409, "duplicate SKU")
                for changes in ({"name": "   "}, {"sku": "X" * 65}, {"status": "archived"}):
                    check(
                        client.post(base, json=payload | changes).status_code == 422,
                        f"invalid create: {next(iter(changes))}",
                    )

                response = client.post(base, json=payload | {"sku": skus[1], "name": "Acceptance B"})
                check(response.status_code == 201, "session works after duplicate failure")
                check(client.get(base).json()["total"] == initial + 2, "list total")
                first = client.get(base, params={"page": 1, "page_size": 1}).json()
                second = client.get(base, params={"page": 2, "page_size": 1}).json()
                check(len(first["items"]) == 1 and first["items"][0]["id"] != second["items"][0]["id"], "pagination")
                check(
                    client.get(base, params={"page": initial + 10, "page_size": 1}).json()["items"] == [], "empty page"
                )
                for query in ({"page": 0}, {"page_size": 101}, {"product_status": "invalid"}):
                    check(client.get(base, params=query).status_code == 422, f"invalid list: {next(iter(query))}")
                check(client.get(f"{base}/invalid-uuid").status_code == 422, "invalid UUID")
                missing = f"{base}/{uuid4()}"
                check(client.get(missing).status_code == 404, "missing detail")

                edited = payload | {"name": "Edited", "version": 1}
                response = client.put(detail, json=edited)
                check(response.status_code == 200 and response.json()["version"] == 2, "edit and increment version")
                check(client.put(detail, json=edited).status_code == 409, "stale edit rejected")
                check(client.get(detail).json()["name"] == "Edited", "stale edit did not overwrite")
                check(
                    client.put(detail, json=edited | {"version": 2, "sku": skus[1]}).status_code == 409,
                    "edit duplicate SKU",
                )
                check(client.get(detail).json()["version"] == 2, "failed edit rolled back")
                check(client.put(missing, json=edited).status_code == 404, "missing edit")

                response = client.post(f"{detail}/archive", json={"version": 2})
                check(
                    response.status_code == 200
                    and response.json()["status"] == "archived"
                    and response.json()["version"] == 3,
                    "archive and increment version",
                )
                check(
                    client.post(f"{detail}/archive", json={"version": 2}).status_code == 409, "stale archive rejected"
                )
                repeated = client.post(f"{detail}/archive", json={"version": 3})
                check(repeated.status_code == 200 and repeated.json()["version"] == 3, "repeated archive keeps version")
                check(client.post(f"{missing}/archive", json={"version": 1}).status_code == 404, "missing archive")
                active = client.get(base, params={"product_status": "active", "page_size": 100}).json()
                archived = client.get(base, params={"product_status": "archived", "page_size": 100}).json()
                check(all(p["status"] == "active" for p in active["items"]), "active filter")
                check(all(p["status"] == "archived" for p in archived["items"]), "archive filter")
                check(active["total"] + archived["total"] == initial + 2, "filtered totals agree")
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(previous_overrides)
            outer.rollback()
            if token:
                sessions_repository.delete_session(redis_client, token)

    try:
        with Session(engine) as session:
            remaining = session.scalar(select(func.count()).select_from(Product).where(Product.sku.in_(skus)))
            check(remaining == 0, "acceptance data rolled back")
    finally:
        engine.dispose()
    print(f"All {checked} checks passed.")


if __name__ == "__main__":
    main()
