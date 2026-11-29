"""成员列表接口验证：真实数据库与 Redis；测试数据回滚，不发送邮件。"""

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
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    settings = get_settings()
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    active, archived, other = [uuid4() for _ in range(3)]
    space_ids = [active, archived, other]
    tokens = {}
    previous = app.dependency_overrides.copy()
    checked = 0

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            outer = connection.begin()  # 外层事务兜底，结束后撤销所有测试数据。

            def isolated_db():
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    yield session

            try:
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    with session.begin():
                        password_hash = hash_password("Test-password-2026!")  # 正式会话要求账号已设置密码。
                        for uid in users.values():
                            session.add(
                                User(
                                    id=uid,
                                    email=f"members-{uid.hex}@example.com",
                                    password_hash=password_hash,
                                    status="active",
                                )
                            )
                        session.flush()
                        for wid in space_ids:
                            owner = users["outsider"] if wid == other else users["owner"]
                            session.add(
                                Workspace(
                                    id=wid,
                                    name="成员列表测试",
                                    owner_id=owner,
                                    status="archived" if wid == archived else "active",
                                )
                            )
                        session.flush()
                        for role in ("owner", "admin", "member", "removed"):
                            session.add(
                                Membership(
                                    workspace_id=active,
                                    user_id=users[role],
                                    role="member" if role == "removed" else role,
                                    status="removed" if role == "removed" else "active",
                                )
                            )
                        session.add(Membership(workspace_id=archived, user_id=users["owner"], role="owner"))
                        session.add(Membership(workspace_id=other, user_id=users["outsider"], role="owner"))

                app.dependency_overrides[get_db] = isolated_db
                for role, uid in users.items():
                    tokens[role] = create_session(redis_client, uid, 1, ttl_seconds=300)

                with TestClient(app) as client:

                    def fetch(role=None, wid=active, params=None):
                        client.cookies.clear()
                        if role is not None:
                            client.cookies.set(settings.session_cookie_name, tokens[role], path=settings.cookie_path)
                        return client.get(f"/api/v1/workspaces/{wid}/members", params=params)

                    check(fetch().status_code == 401, "未登录不能查询成员")
                    response = fetch("owner")
                    check(
                        response.status_code == 200,
                        f"所有者可查询成员，GET 无需 CSRF Token（实际 HTTP {response.status_code}）",
                    )
                    rows = response.json()
                    expected = {str(users[role]) for role in ("owner", "admin", "member")}
                    check(
                        len(rows) == 3 and {row["user_id"] for row in rows} == expected,
                        "只返回当前空间的有效成员，无重复记录",
                    )
                    check(str(users["removed"]) not in {row["user_id"] for row in rows}, "已移除成员不出现在列表中")
                    check(
                        all(set(row) == {"user_id", "email", "role", "created_at"} for row in rows),
                        "仅返回约定字段，不暴露密码或会话信息",
                    )
                    check(
                        all(row["email"] == f"members-{users[row['role']].hex}@example.com" for row in rows),
                        "成员角色与对应用户邮箱正确关联",
                    )
                    check(rows == sorted(rows, key=lambda row: (row["created_at"], row["user_id"])), "成员列表排序稳定")
                    response = fetch("admin")
                    check(response.status_code == 200 and response.json() == rows, "管理员可查询相同的成员列表")
                    response = fetch("member")
                    check(
                        response.status_code == 403 and response.json() == {"detail": "需要工作空间管理员权限"},
                        "普通成员查询返回 403",
                    )
                    for role, wid, label in [
                        ("removed", active, "被移除成员"),
                        ("outsider", active, "外部用户"),
                        ("owner", other, "跨空间访问"),
                        ("owner", archived, "已归档空间"),
                        ("owner", uuid4(), "不存在的空间"),
                    ]:
                        response = fetch(role, wid)
                        check(
                            response.status_code == 404 and response.json() == {"detail": "工作空间不存在或不可访问"},
                            f"{label}统一返回 404",
                        )
                    response = fetch("outsider", other)
                    check(
                        response.status_code == 200
                        and len(response.json()) == 1
                        and response.json()[0]["user_id"] == str(users["outsider"]),
                        "另一空间只能查到自己的成员",
                    )
                    check(
                        fetch("member", params={"user_id": str(users["owner"])}).status_code == 403,
                        "添加 user_id 参数不能冒充所有者",
                    )
                    check(fetch("owner", "not-a-uuid").status_code == 422, "空间编号格式错误返回 422")

                    # 直接调整测试数据，验证旧登录会话会立即采用新权限。
                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        with session.begin():
                            membership = session.get(Membership, (active, users["admin"]))
                            membership.role = "member"
                    check(fetch("admin").status_code == 403, "管理员降为普通成员后，原会话立即失去查询权限")
                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        with session.begin():
                            membership = session.get(Membership, (active, users["admin"]))
                            membership.status = "removed"
                    check(fetch("admin").status_code == 404, "移除成员后，原会话立即失去空间访问权限")
                    response = fetch("owner")
                    check(
                        response.status_code == 200
                        and {row["user_id"] for row in response.json()} == {str(users["owner"]), str(users["member"])},
                        "移除后管理员查询的列表立即更新",
                    )
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        for token in tokens.values():
            delete_session(redis_client, token)

    with Session(engine) as session:
        remaining_users = session.scalar(
            select(func.count()).select_from(User).where(User.id.in_(list(users.values())))
        )
        remaining_spaces = session.scalar(
            select(func.count()).select_from(Workspace).where(Workspace.id.in_(space_ids))
        )
        remaining_members = session.scalar(
            select(func.count()).select_from(Membership).where(Membership.workspace_id.in_(space_ids))
        )
        check(remaining_users == remaining_spaces == remaining_members == 0, "测试用户、空间和成员全部回滚")
    check(all(get_session(redis_client, token) is None for token in tokens.values()), "Redis 测试会话全部清理")
    print(f"工作空间成员列表 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
