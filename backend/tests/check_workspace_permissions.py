"""空间权限业务与异常映射验证；数据回滚，不代表产品 API 已接入权限。"""

from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.web.exception_handlers import register_exception_handlers
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.workspaces.exceptions import WorkspaceNotFoundError, WorkspacePermissionError
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.services.workspace import require_workspace_manager, require_workspace_member


def main() -> None:
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    workspace_id, archived_id = uuid4(), uuid4()
    checked = 0

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def denied(function, expected, label, **kwargs):
        try:
            function(**kwargs)
        except expected:
            check(True, label)
        else:
            raise AssertionError(label)

    with engine.connect() as connection:
        outer = connection.begin()
        try:
            with Session(connection, join_transaction_mode="create_savepoint") as session:
                with session.begin():
                    for uid in users.values():
                        session.add(User(id=uid, email=f"permissions-{uid.hex}@example.com", status="active"))
                    session.flush()
                    session.add(Workspace(id=workspace_id, name="权限测试", owner_id=users["owner"]))
                    session.add(
                        Workspace(id=archived_id, name="已归档测试", owner_id=users["owner"], status="archived")
                    )
                    session.flush()
                    for role in ("owner", "admin", "member", "removed"):
                        session.add(
                            Membership(
                                workspace_id=workspace_id,
                                user_id=users[role],
                                role="member" if role == "removed" else role,
                                status="removed" if role == "removed" else "active",
                            )
                        )
                    session.add(Membership(workspace_id=archived_id, user_id=users["owner"], role="owner"))

            with Session(connection, join_transaction_mode="create_savepoint") as session:
                for role in ("owner", "admin", "member"):
                    member = require_workspace_member(session, workspace_id=workspace_id, user_id=users[role])
                    check(member.role == role, f"{role} 可以通过成员检查")
                for role in ("owner", "admin"):
                    member = require_workspace_manager(session, workspace_id=workspace_id, user_id=users[role])
                    check(member.role == role, f"{role} 可以通过管理权限检查")
                denied(
                    require_workspace_manager,
                    WorkspacePermissionError,
                    "普通成员不能执行管理操作",
                    session=session,
                    workspace_id=workspace_id,
                    user_id=users["member"],
                )
                for role in ("removed", "outsider"):
                    denied(
                        require_workspace_member,
                        WorkspaceNotFoundError,
                        f"{role} 无法访问空间",
                        session=session,
                        workspace_id=workspace_id,
                        user_id=users[role],
                    )
                denied(
                    require_workspace_member,
                    WorkspaceNotFoundError,
                    "所有者也不能访问已归档空间",
                    session=session,
                    workspace_id=archived_id,
                    user_id=users["owner"],
                )
                denied(
                    require_workspace_member,
                    WorkspaceNotFoundError,
                    "不存在的空间被拒绝",
                    session=session,
                    workspace_id=uuid4(),
                    user_id=users["owner"],
                )
        finally:
            outer.rollback()

    # 临时测试应用只验证异常转换，不向正式应用添加测试路由。
    test_app = FastAPI()
    register_exception_handlers(test_app)

    @test_app.get("/missing")
    def missing():
        raise WorkspaceNotFoundError("工作空间不存在或不可访问")

    @test_app.get("/forbidden")
    def forbidden():
        raise WorkspacePermissionError("需要工作空间管理员权限")

    with TestClient(test_app) as client:
        response = client.get("/missing")
        check(
            response.status_code == 404 and response.json() == {"detail": "工作空间不存在或不可访问"},
            "空间不可访问转换为 404",
        )
        response = client.get("/forbidden")
        check(
            response.status_code == 403 and response.json() == {"detail": "需要工作空间管理员权限"},
            "角色权限不足转换为 403",
        )

    with Session(engine) as session:
        remaining_users = session.scalar(
            select(func.count()).select_from(User).where(User.id.in_(list(users.values())))
        )
        remaining_spaces = session.scalar(
            select(func.count()).select_from(Workspace).where(Workspace.id.in_([workspace_id, archived_id]))
        )
        remaining_members = session.scalar(
            select(func.count()).select_from(Membership).where(Membership.workspace_id.in_([workspace_id, archived_id]))
        )
        check(remaining_users == remaining_spaces == remaining_members == 0, "测试用户、空间和成员均已回滚")
    print(f"工作空间权限验证通过：{checked} 项")


if __name__ == "__main__":
    main()
