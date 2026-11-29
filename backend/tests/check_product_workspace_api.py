"""产品空间隔离 HTTP 验证；真实 PostgreSQL/Redis，保存点回滚，不发邮件。"""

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
from app.modules.auth.repositories.sessions import create_session, delete_session, get_session
from app.modules.products.models.product import Product
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    settings = get_settings()
    users = [uuid4() for _ in range(4)]  # A 所有者、B 所有者、A 普通成员、A 管理员。
    spaces = [uuid4(), uuid4()]
    tokens = []
    previous = app.dependency_overrides.copy()
    checked = 0

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            outer = connection.begin()

            def isolated_db():
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    yield session

            try:
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    with session.begin():
                        password_hash = hash_password("Test-password-2026!")
                        for uid in users:
                            session.add(
                                User(id=uid, email=f"product-space-{uid.hex}@example.com", password_hash=password_hash)
                            )
                        session.flush()
                        for index, wid in enumerate(spaces):
                            session.add(Workspace(id=wid, name=f"test-{wid.hex}", owner_id=users[index]))
                        session.flush()
                        for index, wid in enumerate(spaces):
                            session.add(Membership(workspace_id=wid, user_id=users[index], role="owner"))
                        session.add(Membership(workspace_id=spaces[0], user_id=users[2], role="member"))
                        session.add(Membership(workspace_id=spaces[0], user_id=users[3], role="admin"))

                app.dependency_overrides[get_db] = isolated_db
                for uid in users:
                    tokens.append(create_session(redis_client, uid, 1, ttl_seconds=300))
                a, b = [f"/api/v1/workspaces/{wid}/products" for wid in spaces]

                with TestClient(app) as client:

                    def login(index):
                        client.cookies.clear()
                        client.cookies.set(settings.session_cookie_name, tokens[index], path=settings.cookie_path)
                        stored = get_session(redis_client, tokens[index])
                        assert stored is not None
                        client.headers.update(
                            {"Origin": settings.trusted_origins[0], "X-CSRF-Token": stored.csrf_token}
                        )

                    check(client.get(a).status_code == 401, "未登录不能读取产品")
                    login(0)
                    payload = {"sku": "SAME-SKU", "name": "A 产品", "description": None}
                    response = client.post(a, json=payload)
                    check(response.status_code == 201, "所有者可创建产品")
                    pa = response.json()
                    check(client.post(a, json=payload).status_code == 409, "同空间重复 SKU 返回 409")

                    login(1)
                    response = client.post(b, json={**payload, "name": "B 产品"})
                    check(response.status_code == 201, "不同空间允许相同 SKU")
                    pb = response.json()
                    login(0)
                    response = client.get(a)
                    check(
                        response.status_code == 200
                        and response.json()["total"] == 1
                        and [p["id"] for p in response.json()["items"]] == [pa["id"]],
                        "列表和总数仅包含本空间产品",
                    )
                    check(client.get(b).status_code == 404, "替换空间编号不能读取其他空间列表")
                    check(client.get(f"{a}/{pb['id']}").status_code == 404, "替换产品编号不能读取其他空间详情")
                    check(
                        client.put(f"{a}/{pb['id']}", json={**payload, "version": 1}).status_code == 404,
                        "不能跨空间修改产品",
                    )
                    check(
                        client.post(f"{a}/{pb['id']}/archive", json={"version": 1}).status_code == 404,
                        "不能跨空间归档产品",
                    )
                    check(
                        client.post(b, json={**payload, "sku": "OTHER"}).status_code == 404, "不能在未加入空间创建产品"
                    )
                    check(
                        client.post(a, json={**payload, "workspace_id": str(spaces[1])}).status_code == 422,
                        "请求体不能偷偷指定产品归属",
                    )

                    login(2)
                    check(client.get(f"{a}/{pa['id']}").status_code == 200, "普通成员可以读取详情")
                    check(client.post(a, json={**payload, "sku": "MEMBER"}).status_code == 403, "普通成员不能创建")
                    check(
                        client.put(f"{a}/{pa['id']}", json={**payload, "version": 1}).status_code == 403,
                        "普通成员不能编辑",
                    )
                    check(
                        client.post(f"{a}/{pa['id']}/archive", json={"version": 1}).status_code == 403,
                        "普通成员不能归档",
                    )

                    login(3)
                    response = client.put(f"{a}/{pa['id']}", json={**payload, "name": "管理员修改", "version": 1})
                    check(response.status_code == 200 and response.json()["version"] == 2, "管理员可修改且版本递增")
                    check(
                        client.put(f"{a}/{pa['id']}", json={**payload, "version": 1}).status_code == 409,
                        "旧版本修改被拒绝",
                    )
                    check(
                        client.post(f"{a}/{pa['id']}/archive", json={"version": 1}).status_code == 409,
                        "旧版本归档被拒绝",
                    )
                    response = client.post(f"{a}/{pa['id']}/archive", json={"version": 2})
                    check(
                        response.status_code == 200
                        and response.json()["status"] == "archived"
                        and response.json()["version"] == 3,
                        "管理员可归档",
                    )
                    response = client.get(a, params={"product_status": "active"})
                    check(response.status_code == 200 and response.json()["total"] == 0, "状态筛选与总数一致")

                    client.headers.pop("X-CSRF-Token")
                    check(client.post(a, json=payload).status_code == 403, "新路径仍要求 CSRF")
                    check(
                        client.get("/api/v1/products").status_code == 404
                        and client.post("/api/v1/products", json=payload).status_code == 404,
                        "旧无空间入口不可使用",
                    )

                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        with session.begin():
                            member = session.get(Membership, (spaces[0], users[3]))
                            member.role = "member"
                    login(3)
                    check(
                        client.post(a, json={**payload, "sku": "DEMOTED"}).status_code == 403,
                        "角色降级后原会话立即失去写权限",
                    )
                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        with session.begin():
                            member = session.get(Membership, (spaces[0], users[2]))
                            member.status = "removed"
                    login(2)
                    check(client.get(a).status_code == 404, "成员移除后原会话立即失去读权限")
                    login(1)
                    response = client.get(f"{b}/{pb['id']}")
                    check(
                        response.status_code == 200
                        and response.json()["name"] == "B 产品"
                        and response.json()["version"] == 1,
                        "跨空间失败操作未修改 B 产品",
                    )
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        for token in tokens:
            delete_session(redis_client, token)

    with Session(engine) as session:
        counts = [
            session.scalar(select(func.count()).select_from(User).where(User.id.in_(users))),
            session.scalar(select(func.count()).select_from(Workspace).where(Workspace.id.in_(spaces))),
            session.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id.in_(spaces))),
            session.scalar(select(func.count()).select_from(Product).where(Product.workspace_id.in_(spaces))),
        ]
        check(all(count == 0 for count in counts), "测试数据库记录全部回滚")
    check(all(get_session(redis_client, token) is None for token in tokens), "Redis 测试会话全部清理")
    print(f"产品空间隔离验证通过：{checked} 项")


if __name__ == "__main__":
    main()
