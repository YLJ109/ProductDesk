"""工作空间 API 验证：真实数据库和 Redis，预建测试会话，不发送邮件。

数据库使用外层事务和保存点清理，不验证登录流程、独立提交或跨空间隔离。
"""

from uuid import UUID, uuid4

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
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    settings = get_settings()
    user_id = uuid4()
    token = None
    workspace_id = None
    checked = 0
    previous = app.dependency_overrides.copy()

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            outer = connection.begin()

            def isolated_db():
                # 请求内的提交只释放保存点，测试结束后统一回滚。
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    yield session

            try:
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    with session.begin():
                        session.add(
                            User(
                                id=user_id,
                                email=f"workspace-api-{user_id.hex}@example.com",
                                password_hash=hash_password("Test-password-2026!"),
                                status="active",
                            )
                        )

                app.dependency_overrides[get_db] = isolated_db

                # 直接准备测试会话；仍执行真实的登录身份与 CSRF 依赖。
                token = create_session(redis_client, user_id, 1, ttl_seconds=120)
                stored = get_session(redis_client, token)
                assert stored is not None
                headers = {"Origin": settings.trusted_origins[0], "X-CSRF-Token": stored.csrf_token}

                with TestClient(app) as client:
                    url = "/api/v1/workspaces"
                    check(client.post(url, json={"name": "测试空间"}).status_code == 401, "未登录时拒绝创建")
                    client.cookies.set(settings.session_cookie_name, token, path=settings.cookie_path)

                    check(client.post(url, json={"name": "测试空间"}).status_code == 403, "缺少 CSRF Token 时拒绝创建")
                    wrong_headers = {**headers, "X-CSRF-Token": "x" * 43}
                    check(
                        client.post(url, json={"name": "测试空间"}, headers=wrong_headers).status_code == 403,
                        "错误 CSRF Token 被拒绝",
                    )
                    check(client.post(url, json={"name": "   "}, headers=headers).status_code == 422, "空白名称被拒绝")
                    check(
                        client.post(url, json={"name": "A" * 101}, headers=headers).status_code == 422, "超长名称被拒绝"
                    )
                    check(
                        client.post(
                            url, json={"name": "冒用测试", "owner_id": str(uuid4())}, headers=headers
                        ).status_code
                        == 422,
                        "客户端不能指定所有者",
                    )

                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        count = session.scalar(
                            select(func.count()).select_from(Workspace).where(Workspace.owner_id == user_id)
                        )
                        check(count == 0, "被拒绝的请求没有留下空间")

                    response = client.post(url, json={"name": "  API 测试空间  "}, headers=headers)
                    check(response.status_code == 201, "创建成功返回 201")
                    data = response.json()
                    workspace_id = UUID(data["id"])
                    check(data["name"] == "API 测试空间", "响应名称去除首尾空白")
                    check(data["owner_id"] == str(user_id), "所有者来自当前登录身份")
                    check(
                        data["status"] == "active" and bool(data["created_at"]) and bool(data["updated_at"]),
                        "响应包含状态与时间",
                    )

                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        workspace = session.get(Workspace, workspace_id)
                        membership = session.get(Membership, (workspace_id, user_id))
                        check(workspace is not None and workspace.owner_id == user_id, "数据库空间归属正确")
                        check(
                            membership is not None and membership.role == "owner" and membership.status == "active",
                            "数据库同时建立有效 owner 成员",
                        )
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        if token is not None:
            delete_session(redis_client, token)

    with Session(engine) as session:
        check(session.get(User, user_id) is None, "测试用户已回滚")
        if workspace_id is not None:
            check(
                session.get(Workspace, workspace_id) is None
                and session.get(Membership, (workspace_id, user_id)) is None,
                "测试空间和成员已回滚",
            )
    check(get_session(redis_client, token) is None, "Redis 测试会话已清理")
    print(f"工作空间 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
