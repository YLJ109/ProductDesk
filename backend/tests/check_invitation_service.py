"""邀请创建业务验证：真实 PostgreSQL、外层事务回滚；不发送邮件、不使用 Redis。

不验证 HTTP、接受邀请、独立连接提交或并发行为。
"""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils.security import invitation_token_digest
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.workspaces.exceptions import (
    WorkspaceMemberAlreadyExistsError,
    WorkspaceNotFoundError,
    WorkspacePermissionError,
)
from app.modules.workspaces.models.invitation import Invitation
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.repositories import invitation as invitation_repository
from app.modules.workspaces.schemas.invitation import InvitationCreate
from app.modules.workspaces.services import invitation as invitation_service


def main() -> None:
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    emails = {role: f"invite-{uid.hex}@example.com" for role, uid in users.items()}
    active, archived, other = uuid4(), uuid4(), uuid4()
    spaces = [active, archived, other]
    checked = 0

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with engine.connect() as connection:
        outer = connection.begin()

        def db():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        def create(actor="owner", role="member", email=None, wid=active):
            with db() as session:
                data = InvitationCreate(email=email or f"new-{uuid4().hex}@example.com", role=role)
                return invitation_service.create_invitation(session, data, workspace_id=wid, user_id=users[actor])

        def count():
            with db() as session:
                return session.scalar(
                    select(func.count()).select_from(Invitation).where(Invitation.workspace_id.in_(spaces))
                )

        def denied(expected, label, **kwargs):
            before = count()
            try:
                create(**kwargs)
            except expected:
                check(count() == before, label + "，不留下邀请记录")
            else:
                raise AssertionError(label)

        try:
            with db() as session:
                with session.begin():
                    # 直接测试业务层，无需签发登录会话。
                    for role, uid in users.items():
                        session.add(User(id=uid, email=emails[role], status="active"))
                    session.flush()
                    for wid in spaces:
                        session.add(
                            Workspace(
                                id=wid,
                                name="邀请业务测试",
                                owner_id=users["outsider"] if wid == other else users["owner"],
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

            # 用不同于默认值的 90 秒验证配置确实生效，并捕获 days/seconds 写错。
            before = datetime.now(UTC)
            with patch.object(
                invitation_service, "get_settings", return_value=SimpleNamespace(invitation_ttl_seconds=90)
            ):
                result, token = create(email=f"NEW-{uuid4().hex}@EXAMPLE.COM")
            after = datetime.now(UTC)
            check(result.workspace_id == active and result.role == "member", "所有者可以邀请尚未注册的普通成员")
            check(result.email == str(result.email).lower(), "受邀邮箱统一为小写")
            check(
                before + timedelta(seconds=90) <= result.expires_at <= after + timedelta(seconds=90),
                "有效期使用配置中的秒数",
            )
            check(result.accepted_at is None, "新邀请尚未接受")
            check(len(token) == 43 and all(c.isalnum() or c in "-_" for c in token), "原始凭证格式可用于邀请链接")
            with db() as session:
                stored = session.get(Invitation, result.id)
                check(
                    stored is not None
                    and stored.token_digest == invitation_token_digest(token)
                    and stored.token_digest != token,
                    "数据库保存凭证摘要而非原始凭证",
                )
                check(stored.invited_by == users["owner"] and stored.email == result.email, "邀请人与受邀邮箱记录正确")
            check(
                "token_digest" not in result.model_dump() and "token" not in result.model_dump(),
                "响应格式不包含凭证或摘要",
            )

            admin_invitation, second_token = create(role="admin")
            check(admin_invitation.role == "admin", "所有者可以邀请管理员")
            check(second_token != token, "不同邀请生成不同的随机凭证")
            admin_result, _ = create(actor="admin")
            check(admin_result.role == "member", "管理员可以邀请普通成员")
            denied(WorkspacePermissionError, "管理员不能邀请管理员", actor="admin", role="admin")
            denied(WorkspacePermissionError, "普通成员不能创建邀请", actor="member")
            denied(WorkspaceNotFoundError, "外部用户不能创建邀请", actor="outsider")
            denied(WorkspaceNotFoundError, "已移除成员不能创建邀请", actor="removed")
            denied(WorkspaceNotFoundError, "不能向未加入的空间发邀请", wid=other)
            denied(WorkspaceNotFoundError, "已归档空间不能创建邀请", wid=archived)
            denied(WorkspaceNotFoundError, "不存在的空间不能创建邀请", wid=uuid4())
            for role in ("owner", "admin", "member"):
                denied(WorkspaceMemberAlreadyExistsError, f"已有 {role} 成员不能重复邀请", email=emails[role].upper())
            restored, _ = create(email=emails["removed"])
            check(restored.email == emails["removed"], "被移除的成员允许重新邀请")
            outsider, _ = create(email=emails["outsider"])
            check(outsider.email == emails["outsider"], "其他空间的用户可以收到本空间邀请")
            with db() as session:
                membership = session.get(Membership, (active, users["removed"]))
                check(
                    membership.status == "removed" and session.get(Membership, (active, users["outsider"])) is None,
                    "创建邀请不会提前添加或恢复成员",
                )

            # 在 INSERT 已执行后故意失败，确认业务事务撤销写入。
            original = invitation_repository.create_invitation

            def insert_then_fail(*args, **kwargs):
                original(*args, **kwargs)
                raise RuntimeError("模拟写入后失败")

            before_count = count()
            with patch.object(invitation_repository, "create_invitation", side_effect=insert_then_fail):
                try:
                    create()
                except RuntimeError as error:
                    assert str(error) == "模拟写入后失败"
                else:
                    raise AssertionError("预期写入失败")
            check(count() == before_count, "插入邀请后发生异常，记录随事务回滚")
        finally:
            outer.rollback()

    with Session(engine) as session:
        remaining = [
            session.scalar(select(func.count()).select_from(User).where(User.id.in_(list(users.values())))),
            session.scalar(select(func.count()).select_from(Workspace).where(Workspace.id.in_(spaces))),
            session.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id.in_(spaces))),
            session.scalar(select(func.count()).select_from(Invitation).where(Invitation.workspace_id.in_(spaces))),
        ]
        check(all(value == 0 for value in remaining), "测试用户、空间、成员和邀请全部回滚")
    print(f"邀请创建业务验证通过：{checked} 项")


if __name__ == "__main__":
    main()
