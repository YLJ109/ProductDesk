"""知识库业务验证：真实数据库、外层事务回滚；不需要 Redis，不发邮件。"""

from unittest.mock import patch
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.repositories import knowledge_base as repository
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseCreate
from app.modules.knowledge.services.knowledge_base import create_knowledge_base, list_knowledge_bases
from app.modules.workspaces.exceptions import WorkspaceNotFoundError, WorkspacePermissionError
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    active, other, archived = [uuid4() for _ in range(3)]
    spaces = [active, other, archived]
    checked = 0

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with engine.connect() as connection:
        outer = connection.begin()

        def db():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        def create(role="owner", wid=active, **values):
            with db() as session:
                return create_knowledge_base(
                    session, KnowledgeBaseCreate(**values), workspace_id=wid, user_id=users[role]
                )

        def listing(role="owner", wid=active):
            with db() as session:
                return list_knowledge_bases(session, workspace_id=wid, user_id=users[role])

        def denied(action, error, label):
            try:
                action()
            except error:
                check(True, label)
            else:
                raise AssertionError(label)

        def count():
            with db() as session:
                return session.scalar(
                    select(func.count()).select_from(KnowledgeBase).where(KnowledgeBase.workspace_id.in_(spaces))
                )

        try:
            with db() as session, session.begin():
                session.add_all(
                    [User(id=uid, email=f"kb-{uid.hex}@example.com", status="active") for uid in users.values()]
                )
                session.flush()
                for wid in spaces:
                    owner = users["outsider"] if wid == other else users["owner"]
                    session.add(
                        Workspace(
                            id=wid,
                            name="知识库测试空间",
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
                session.add(Membership(workspace_id=other, user_id=users["outsider"], role="owner", status="active"))
                session.add(Membership(workspace_id=archived, user_id=users["owner"], role="owner", status="active"))

            private = create(name="  内部资料  ")
            check(
                private.name == "内部资料" and private.visibility == "managers",
                "所有者可创建，名称去空白，默认仅管理员可见",
            )
            check(
                private.workspace_id == active
                and private.id is not None
                and private.created_at is not None
                and private.updated_at is not None,
                "响应包含正确归属、编号和时间",
            )
            shared = create("admin", name="产品说明", visibility="workspace")
            check(shared.visibility == "workspace", "管理员可创建空间成员可见的知识库")
            create("outsider", other, name="另一个空间的资料", visibility="workspace")
            before = count()
            denied(lambda: create("member", name="越权创建"), WorkspacePermissionError, "普通成员不能创建知识库")
            for role, wid in (
                ("removed", active),
                ("outsider", active),
                ("owner", other),
                ("owner", archived),
                ("owner", uuid4()),
            ):
                denied(
                    lambda role=role, wid=wid: create(role, wid, name="拒绝创建"),
                    WorkspaceNotFoundError,
                    "无效成员、跨空间、归档或不存在空间不能创建",
                )
            check(count() == before, "被拒绝的创建没有留下记录")

            expected = {private.id, shared.id}
            for role in ("owner", "admin"):
                rows = listing(role)
                check({row.id for row in rows} == expected, f"{role} 可查看当前空间全部知识库，不能看到其他空间")
                check(
                    rows == sorted(rows, key=lambda row: (-row.created_at.timestamp(), row.id)), f"{role} 列表排序稳定"
                )
            check([row.id for row in listing("member")] == [shared.id], "普通成员可查询，但看不到仅管理员可见的知识库")
            for role, wid in (
                ("removed", active),
                ("outsider", active),
                ("owner", other),
                ("owner", archived),
                ("owner", uuid4()),
            ):
                denied(
                    lambda role=role, wid=wid: listing(role, wid),
                    WorkspaceNotFoundError,
                    "无效成员和不可访问空间不能查询",
                )

            # 改变数据库角色，验证查询不缓存先前权限。
            with db() as session, session.begin():
                session.get(Membership, (active, users["admin"])).role = "member"
            check([row.id for row in listing("admin")] == [shared.id], "管理员降级后立即看不到内部资料")
            with db() as session, session.begin():
                session.get(Membership, (active, users["admin"])).status = "removed"
            denied(lambda: listing("admin"), WorkspaceNotFoundError, "成员移除后立即失去查询权限")

            for payload in (
                {"name": "   "},
                {"name": "x" * 101},
                {"name": "测试", "visibility": "public"},
                {"name": "测试", "workspace_id": str(other)},
            ):
                denied(
                    lambda payload=payload: KnowledgeBaseCreate(**payload),
                    ValidationError,
                    "Schema 拒绝空白、超长、非法范围或伪造归属",
                )

            original = repository.create_knowledge_base

            def write_then_fail(*args, **kwargs):
                original(*args, **kwargs)
                raise RuntimeError("kb-test-rollback")

            before = count()
            with patch.object(repository, "create_knowledge_base", side_effect=write_then_fail):
                denied(lambda: create(name="应回滚"), RuntimeError, "模拟写入后的业务异常")
            check(count() == before, "创建失败时事务回滚，没有残留知识库")
        finally:
            outer.rollback()

    with Session(engine) as session:
        remaining = [
            session.scalar(select(func.count()).select_from(model).where(column.in_(ids)))
            for model, column, ids in (
                (KnowledgeBase, KnowledgeBase.workspace_id, spaces),
                (Membership, Membership.workspace_id, spaces),
                (Workspace, Workspace.id, spaces),
                (User, User.id, list(users.values())),
            )
        ]
        check(all(value == 0 for value in remaining), "本轮知识库、成员、空间和用户全部回滚")
    print(f"知识库业务验证通过：{checked} 项")


if __name__ == "__main__":
    main()
