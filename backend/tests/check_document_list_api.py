"""文档列表接口：真实数据库和 Redis；记录回滚、会话清理，不创建文件。"""

from datetime import UTC, datetime, timedelta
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
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    checked = 0
    settings = get_settings()
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    spaces = [uuid4(), uuid4(), uuid4()]
    bases = {name: uuid4() for name in ("shared", "private", "other", "empty", "archived")}
    ids = [uuid4() for _ in range(6)]
    tokens = {}
    previous = app.dependency_overrides.copy()

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            outer = connection.begin()

            def db():
                return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

            def isolated_db():
                with db() as session:
                    yield session

            try:
                with db() as session, session.begin():
                    password = hash_password("List-test-2026!")
                    session.add_all(
                        [
                            User(
                                id=uid, email=f"doc-list-{uid.hex}@example.com", password_hash=password, status="active"
                            )
                            for uid in users.values()
                        ]
                    )
                    session.flush()
                    for i, wid in enumerate(spaces):
                        session.add(
                            Workspace(
                                id=wid,
                                name="文档列表测试",
                                owner_id=users["owner"],
                                status="archived" if i == 2 else "active",
                            )
                        )
                    session.flush()
                    for role in ("owner", "admin", "member", "removed"):
                        session.add(
                            Membership(
                                workspace_id=spaces[0],
                                user_id=users[role],
                                role="member" if role == "removed" else role,
                                status="removed" if role == "removed" else "active",
                            )
                        )
                    for wid in spaces[1:]:
                        session.add(Membership(workspace_id=wid, user_id=users["owner"], role="owner", status="active"))
                    for name, bid in bases.items():
                        wid = spaces[1] if name == "other" else spaces[2] if name == "archived" else spaces[0]
                        session.add(
                            KnowledgeBase(
                                id=bid,
                                workspace_id=wid,
                                name=name,
                                visibility="managers" if name == "private" else "workspace",
                            )
                        )
                    session.flush()
                    now = datetime.now(UTC)
                    for i, did in enumerate(ids):
                        name = "private" if i == 4 else "other" if i == 5 else "shared"
                        session.add(
                            Document(
                                id=did,
                                workspace_id=spaces[1] if i == 5 else spaces[0],
                                knowledge_base_id=bases[name],
                                filename=f"manual-{i}.txt",
                                content_hash="a" * 64,
                                size_bytes=10,
                                created_at=now - timedelta(days=1) if i == 2 else now,
                                deleted_at=now if i == 3 else None,
                            )
                        )

                app.dependency_overrides[get_db] = isolated_db
                for role, uid in users.items():
                    tokens[role] = create_session(redis_client, uid, 1, ttl_seconds=300)

                with TestClient(app) as client:

                    def fetch(role="owner", name="shared", wid=None, bid=None, params=None):
                        client.cookies.clear()
                        # GET 故意不发送 CSRF Token。
                        if role:
                            client.cookies.set(settings.session_cookie_name, tokens[role], path=settings.cookie_path)
                        return client.get(
                            f"/api/v1/workspaces/{wid or spaces[0]}/knowledge-bases/{bid or bases[name]}/documents",
                            params=params,
                        )

                    check(fetch(None).status_code == 401, "未登录不能查询文档")
                    expected = sorted(ids[:2], reverse=True) + [ids[2]]
                    for role in ("owner", "admin", "member"):
                        response = fetch(role)
                        check(response.status_code == 200, f"{role} 可查询共享知识库，GET 无需 CSRF")
                        body = response.json()
                        check(
                            [item["id"] for item in body["items"]] == list(map(str, expected)),
                            "按创建时间和编号稳定排序，排除删除及其他知识库文档",
                        )
                        check(
                            body["total"] == 3 and body["page"] == 1 and body["page_size"] == 10,
                            "总数和默认分页参数正确",
                        )
                    first = fetch(params={"page": 1, "page_size": 2}).json()
                    second = fetch(params={"page": 2, "page_size": 2}).json()
                    check(
                        [x["id"] for x in first["items"] + second["items"]] == list(map(str, expected)),
                        "相邻两页没有重复或遗漏",
                    )
                    check(first["total"] == second["total"] == 3, "各页总数一致")
                    beyond = fetch(params={"page": 10, "page_size": 2}).json()
                    check(beyond["items"] == [] and beyond["total"] == 3, "超出末页返回空列表但保留总数")
                    empty = fetch(name="empty").json()
                    check(empty["items"] == [] and empty["total"] == 0, "空知识库正常返回")
                    check(
                        "content_hash" not in first["items"][0] and "object_key" not in first["items"][0],
                        "列表不泄露内部存储信息",
                    )
                    for role in ("owner", "admin"):
                        response = fetch(role, name="private")
                        check(response.status_code == 200 and response.json()["total"] == 1, f"{role} 可查询内部资料")
                    hidden = fetch("member", name="private")
                    missing = fetch("member", bid=uuid4())
                    check(
                        hidden.status_code == missing.status_code == 404 and hidden.json() == missing.json(),
                        "内部知识库和不存在知识库对普通成员返回相同结果",
                    )
                    check(
                        fetch(
                            "member",
                            name="private",
                            params={"user_id": str(users["owner"]), "include_managers_only": "true"},
                        ).status_code
                        == 404,
                        "查询参数不能伪造管理员身份",
                    )
                    for role in ("removed", "outsider"):
                        check(fetch(role).status_code == 404, f"{role} 无法读取文档")
                    check(fetch(name="other").status_code == 404, "其他空间知识库不能混入当前路径")
                    response = fetch(name="other", wid=spaces[1])
                    check(
                        response.status_code == 200 and response.json()["items"][0]["id"] == str(ids[5]),
                        "成员有权限的另一个空间独立查询",
                    )
                    check(fetch(name="archived", wid=spaces[2]).status_code == 404, "已归档空间拒绝查询")
                    for params in ({"page": 0}, {"page": -1}, {"page_size": 0}, {"page_size": 101}, {"page": "abc"}):
                        check(fetch(params=params).status_code == 422, "非法分页参数被接口拒绝")
                    check(fetch(bid="invalid").status_code == 422, "非法知识库编号被拒绝")
                    with db() as session, session.begin():
                        session.get(Membership, (spaces[0], users["admin"])).role = "member"
                    check(fetch("admin", name="private").status_code == 404, "管理员降级后原会话立即失去内部资料访问权")
                    with db() as session, session.begin():
                        session.get(Membership, (spaces[0], users["admin"])).status = "removed"
                    check(fetch("admin").status_code == 404, "成员移除后原会话不能访问共享资料")
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        for token in tokens.values():
            delete_session(redis_client, token)

    with Session(engine) as session:
        for model, column, values in (
            (Document, Document.id, ids),
            (KnowledgeBase, KnowledgeBase.id, list(bases.values())),
            (Membership, Membership.workspace_id, spaces),
            (Workspace, Workspace.id, spaces),
            (User, User.id, list(users.values())),
        ):
            check(
                session.scalar(select(func.count()).select_from(model).where(column.in_(values))) == 0,
                f"{model.__tablename__} 测试记录已回滚",
            )
    check(all(get_session(redis_client, token) is None for token in tokens.values()), "Redis 测试会话已清理")
    print(f"文档列表 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
