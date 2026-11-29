"""空间列表隔离验证：真实 PostgreSQL/Redis，外层事务回滚；不验证产品隔离。"""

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
    users = [uuid4() for _ in range(3)]
    own, joined, removed, archived, other = [uuid4() for _ in range(5)]
    workspace_ids = [own, joined, removed, archived, other]
    tokens = []
    previous = app.dependency_overrides.copy()
    checked = 0

    def check(condition: bool, label: str) -> None:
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
                                User(
                                    id=uid,
                                    email=f"space-list-{uid.hex}@example.com",
                                    password_hash=password_hash,
                                    status="active",
                                )
                            )
                        session.flush()  # 先建立用户，满足空间外键。
                        for wid in workspace_ids:
                            owner_id = users[0] if wid == own else users[1]
                            session.add(
                                Workspace(
                                    id=wid,
                                    name=f"test-{wid.hex}",
                                    owner_id=owner_id,
                                    status="archived" if wid == archived else "active",
                                )
                            )
                        session.flush()
                        for wid in workspace_ids:
                            owner_id = users[0] if wid == own else users[1]
                            session.add(Membership(workspace_id=wid, user_id=owner_id, role="owner", status="active"))
                        for wid in [joined, removed, archived]:
                            session.add(
                                Membership(
                                    workspace_id=wid,
                                    user_id=users[0],
                                    role="member",
                                    status="removed" if wid == removed else "active",
                                )
                            )

                app.dependency_overrides[get_db] = isolated_db
                for uid in users:
                    tokens.append(create_session(redis_client, uid, 1, ttl_seconds=120))

                with TestClient(app) as client:
                    url = "/api/v1/workspaces"
                    check(client.get(url).status_code == 401, "未登录不能查询空间")

                    def fetch(index: int, params=None):
                        client.cookies.clear()
                        client.cookies.set(settings.session_cookie_name, tokens[index], path=settings.cookie_path)
                        return client.get(url, params=params)

                    response = fetch(0)
                    check(response.status_code == 200, "已登录 GET 请求无需 CSRF Token")
                    rows = response.json()
                    ids = {row["id"] for row in rows}
                    check(str(own) in ids, "可以看到自己创建的空间")
                    check(str(joined) in ids, "可以看到以普通成员身份加入的空间")
                    check(str(removed) not in ids, "已移除的成员关系不返回")
                    check(str(archived) not in ids, "已归档的空间不返回")
                    check(str(other) not in ids, "未加入的其他空间不返回")
                    check(ids == {str(own), str(joined)} and len(rows) == 2, "列表无额外数据或重复记录")
                    check(rows == sorted(rows, key=lambda row: (row["created_at"], row["id"])), "列表排序稳定")

                    response = fetch(0, {"user_id": str(users[1])})
                    check(
                        response.status_code == 200 and {row["id"] for row in response.json()} == ids,
                        "查询参数不能冒用其他用户",
                    )

                    response = fetch(1)
                    expected = {str(joined), str(removed), str(other)}
                    check(
                        response.status_code == 200 and {row["id"] for row in response.json()} == expected,
                        "切换账号按新的成员关系查询",
                    )
                    response = fetch(2)
                    check(response.status_code == 200 and response.json() == [], "没有加入空间时返回空列表")

                    # 保留同一登录会话，修改成员关系后下一次查询应立即生效。
                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        with session.begin():
                            membership = session.get(Membership, (joined, users[0]))
                            assert membership is not None
                            membership.status = "removed"
                    response = fetch(0)
                    check(
                        response.status_code == 200 and {row["id"] for row in response.json()} == {str(own)},
                        "移除成员后无需重新登录，列表立即更新",
                    )
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        for token in tokens:
            delete_session(redis_client, token)

    with Session(engine) as session:
        count_users = session.scalar(select(func.count()).select_from(User).where(User.id.in_(users)))
        count_spaces = session.scalar(
            select(func.count()).select_from(Workspace).where(Workspace.id.in_(workspace_ids))
        )
        count_members = session.scalar(
            select(func.count()).select_from(Membership).where(Membership.workspace_id.in_(workspace_ids))
        )
        check(count_users == count_spaces == count_members == 0, "测试用户、空间和成员已全部回滚")
    check(all(get_session(redis_client, token) is None for token in tokens), "Redis 测试会话已清理")
    print(f"工作空间列表 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
