"""知识库接口验证：真实数据库与 Redis；测试数据回滚，不发送邮件。"""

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
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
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
                                    email=f"kb-api-{uid.hex}@example.com",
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
                                    name="知识库接口测试",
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
                    base = f"/api/v1/workspaces/{active}/knowledge-bases"

                    def login(role=None):
                        client.cookies.clear()
                        client.headers.pop("X-CSRF-Token", None)
                        client.headers["Origin"] = settings.trusted_origins[0]
                        if role is not None:
                            client.cookies.set(settings.session_cookie_name, tokens[role], path=settings.cookie_path)
                            stored = get_session(redis_client, tokens[role])
                            assert stored is not None
                            client.headers["X-CSRF-Token"] = stored.csrf_token

                    def fetch(role="owner", wid=active, params=None):
                        login(role)
                        client.headers.pop("X-CSRF-Token", None)
                        return client.get(f"/api/v1/workspaces/{wid}/knowledge-bases", params=params)

                    def create(role="owner", wid=active, payload=None):
                        login(role)
                        return client.post(
                            f"/api/v1/workspaces/{wid}/knowledge-bases",
                            json=payload if payload is not None else {"name": "内部资料"},
                        )

                    check(fetch(None).status_code == 401, "未登录不能查询知识库")
                    check(create(None).status_code == 401, "未登录不能创建知识库")
                    response = fetch()
                    check(
                        response.status_code == 200 and response.json() == [], "空知识库列表返回空数组，GET 无需 CSRF"
                    )
                    login("owner")
                    client.headers.pop("X-CSRF-Token")
                    check(client.post(base, json={"name": "拒绝"}).status_code == 403, "创建缺少 CSRF 时被拒绝")
                    client.headers["X-CSRF-Token"] = "invalid"
                    check(client.post(base, json={"name": "拒绝"}).status_code == 403, "错误 CSRF 被拒绝")
                    login("owner")
                    client.headers["Origin"] = "https://untrusted.example"
                    check(client.post(base, json={"name": "拒绝"}).status_code == 403, "不可信来源不能创建")
                    response = create(payload={"name": "  内部资料  "})
                    check(response.status_code == 201, f"所有者可以创建（实际 HTTP {response.status_code}）")
                    private = response.json()
                    check(
                        private["name"] == "内部资料" and private["visibility"] == "managers",
                        "名称去空白，默认仅管理员可见",
                    )
                    check(
                        set(private) == {"id", "workspace_id", "name", "visibility", "created_at", "updated_at"}
                        and private["workspace_id"] == str(active),
                        "响应字段和空间归属正确",
                    )
                    response = create("admin", payload={"name": "产品说明", "visibility": "workspace"})
                    check(response.status_code == 201, "管理员可以创建空间成员可见的知识库")
                    shared = response.json()
                    response = create("outsider", other, {"name": "其他空间", "visibility": "workspace"})
                    check(response.status_code == 201, "另一空间可独立创建知识库")
                    check(create("member").status_code == 403, "普通成员不能创建")
                    for actor in ("owner", "admin"):
                        response = fetch(actor)
                        check(
                            response.status_code == 200
                            and {row["id"] for row in response.json()} == {private["id"], shared["id"]},
                            f"{actor} 只看到本空间的全部知识库",
                        )
                    response = fetch("member")
                    check(
                        response.status_code == 200 and response.json() == [shared],
                        "普通成员只能看到空间成员可见的知识库",
                    )
                    response = fetch("member", params={"include_managers_only": "true", "user_id": str(users["owner"])})
                    check(
                        response.status_code == 200 and response.json() == [shared],
                        "查询参数不能伪造角色或开启内部资料访问",
                    )
                    for actor, wid in (
                        ("removed", active),
                        ("outsider", active),
                        ("owner", other),
                        ("owner", archived),
                        ("owner", uuid4()),
                    ):
                        for response in (fetch(actor, wid), create(actor, wid)):
                            check(
                                response.status_code == 404
                                and response.json() == {"detail": "工作空间不存在或不可访问"},
                                "不可访问空间的读取和写入统一拒绝",
                            )
                    for payload in (
                        {"name": "   "},
                        {"name": "x" * 101},
                        {"name": "测试", "visibility": "public"},
                        {"name": "测试", "workspace_id": str(other)},
                    ):
                        check(create(payload=payload).status_code == 422, "请求校验拒绝空白、超长、非法范围或伪造归属")
                    check(fetch(wid="invalid").status_code == 422, "空间编号格式错误被拒绝")
                    check(len(fetch().json()) == 2, "被拒绝的创建没有留下知识库记录")
                    with Session(connection, join_transaction_mode="create_savepoint") as session, session.begin():
                        session.get(Membership, (active, users["admin"])).role = "member"
                    response = fetch("admin")
                    check(
                        response.status_code == 200 and response.json() == [shared],
                        "降级后原登录会话立即看不到内部资料",
                    )
                    check(create("admin").status_code == 403, "降级后原会话不能创建知识库")
                    with Session(connection, join_transaction_mode="create_savepoint") as session, session.begin():
                        session.get(Membership, (active, users["admin"])).status = "removed"
                    check(fetch("admin").status_code == 404, "移除后原会话不能访问知识库")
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
        remaining_kbs = session.scalar(
            select(func.count()).select_from(KnowledgeBase).where(KnowledgeBase.workspace_id.in_(space_ids))
        )
        check(
            remaining_users == remaining_spaces == remaining_members == remaining_kbs == 0,
            "测试知识库、用户、空间和成员全部回滚",
        )
    check(all(get_session(redis_client, token) is None for token in tokens.values()), "Redis 测试会话全部清理")
    print(f"知识库 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
