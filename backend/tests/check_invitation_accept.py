"""接受邀请业务回归：真实 PostgreSQL，外层事务回滚，不发送邮件。

顺序执行验证业务规则与回滚；不代表多连接并发或 HTTP 接口已经验收。
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils.security import generate_invitation_token, hash_password, invitation_token_digest
from app.db.session import engine
from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.auth.models.user import User
from app.modules.workspaces.exceptions import (
    InvitationEmailMismatchError,
    InvitationInvalidError,
    WorkspaceMemberAlreadyExistsError,
)
from app.modules.workspaces.models.invitation import Invitation
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.repositories import workspace as workspace_repository
from app.modules.workspaces.services.invitation import accept_invitation


def main() -> None:
    checked = 0
    user_ids, space_ids = [], []
    password_hash = hash_password("Test-password-2026!")

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with engine.connect() as connection:
        outer = connection.begin()

        def db():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        def fixture(
            *,
            role="member",
            inviter_role="owner",
            inviter_status="active",
            space_status="active",
            target_role=None,
            target_status="active",
            account_status="active",
            password=True,
            expired=False,
            used=False,
            mismatch=False,
        ):
            # 每个场景使用独立账号和空间，避免前一个用例改变后一个用例的条件。
            owner, target, wid = uuid4(), uuid4(), uuid4()
            user_ids.extend([owner, target])
            space_ids.append(wid)
            email = f"accept-{target.hex}@example.com"
            token = generate_invitation_token()
            with db() as session:
                with session.begin():
                    session.add_all(
                        [
                            User(
                                id=owner,
                                email=f"owner-{owner.hex}@example.com",
                                status="active",
                                password_hash=password_hash,
                            ),
                            User(
                                id=target,
                                email=email,
                                status=account_status,
                                password_hash=password_hash if password else None,
                            ),
                        ]
                    )
                    session.flush()
                    session.add(Workspace(id=wid, name="接受邀请测试", owner_id=owner, status=space_status))
                    session.flush()
                    session.add(Membership(workspace_id=wid, user_id=owner, role=inviter_role, status=inviter_status))
                    if target_role:
                        session.add(
                            Membership(workspace_id=wid, user_id=target, role=target_role, status=target_status)
                        )
                    invitation = Invitation(
                        workspace_id=wid,
                        email=f"other-{uuid4().hex}@example.com" if mismatch else email,
                        role=role,
                        token_digest=invitation_token_digest(token),
                        invited_by=owner,
                        expires_at=datetime.now(UTC) + timedelta(seconds=-60 if expired else 600),
                        accepted_at=datetime.now(UTC) if used else None,
                    )
                    session.add(invitation)
                    session.flush()
                    iid = invitation.id
            return token, target, wid, iid

        def snapshot(case):
            _, target, wid, iid = case
            with db() as session:
                member = session.get(Membership, (wid, target))
                invitation = session.get(Invitation, iid)
                return (
                    None if member is None else (member.role, member.status, member.created_at),
                    invitation.accepted_at,
                )

        def accept(case):
            with db() as session:
                return accept_invitation(session, case[0], user_id=case[1])

        def denied(case, exception, label):
            before = snapshot(case)
            try:
                accept(case)
            except exception:
                check(snapshot(case) == before, label + "，成员和邀请保持不变")
            else:
                raise AssertionError(label)

        try:
            case = fixture()
            result = accept(case)
            check(result.workspace_id == case[2] and result.accepted_at is not None, "正确邮箱可接受邀请并取得空间编号")
            state = snapshot(case)
            check(state[0][:2] == ("member", "active") and state[1] == result.accepted_at, "成员关系和接受时间同时保存")
            denied(case, InvitationInvalidError, "同一邀请不能重复接受")

            case = fixture(role="admin")
            accept(case)
            check(snapshot(case)[0][:2] == ("admin", "active"), "所有者邀请的管理员可正确加入")
            case = fixture(inviter_role="admin")
            accept(case)
            check(snapshot(case)[0][:2] == ("member", "active"), "管理员发出的普通成员邀请有效")
            case = fixture(target_role="admin", target_status="removed")
            old_created = snapshot(case)[0][2]
            accept(case)
            state = snapshot(case)
            check(state[0] == ("member", "active", old_created), "已移除成员按邀请角色恢复，保留首次加入时间")

            for kwargs, exception, label in [
                ({"mismatch": True}, InvitationEmailMismatchError, "错误邮箱不能接受"),
                ({"expired": True}, InvitationInvalidError, "过期邀请不能接受"),
                ({"used": True}, InvitationInvalidError, "已使用邀请不能接受"),
                ({"space_status": "archived"}, InvitationInvalidError, "已归档空间的邀请失效"),
                ({"inviter_status": "removed"}, InvitationInvalidError, "邀请人已被移除时邀请失效"),
                ({"inviter_role": "member"}, InvitationInvalidError, "邀请人已降为普通成员时邀请失效"),
                (
                    {"role": "admin", "inviter_role": "admin"},
                    InvitationInvalidError,
                    "邀请人不再是所有者时不能授予管理员",
                ),
                ({"account_status": "disabled"}, AccountUnavailableError, "被禁用账号不能接受"),
                ({"password": False}, AccountUnavailableError, "尚未设置密码的账号不能接受"),
                (
                    {"target_role": "member", "role": "admin"},
                    WorkspaceMemberAlreadyExistsError,
                    "已有普通成员不会被邀请提升权限",
                ),
                ({"target_role": "admin"}, WorkspaceMemberAlreadyExistsError, "已有管理员不会被邀请降级"),
            ]:
                denied(fixture(**kwargs), exception, label)

            case = fixture()
            for token, label in [
                ("short", "长度错误"),
                ("!" * 43, "字符错误"),
                (generate_invitation_token(), "不存在"),
            ]:
                denied((token, *case[1:]), InvitationInvalidError, f"{label}的凭证被拒绝")
            denied((case[0], uuid4(), case[2], case[3]), AccountUnavailableError, "不存在的用户被拒绝")

            # 模拟两个不同邀请先后到达同一成员关系；真实并发需另做多连接测试。
            first = fixture()
            second_token = generate_invitation_token()
            with db() as session:
                with session.begin():
                    original = session.get(Invitation, first[3])
                    second = Invitation(
                        workspace_id=first[2],
                        email=original.email,
                        role="admin",
                        token_digest=invitation_token_digest(second_token),
                        invited_by=original.invited_by,
                        expires_at=original.expires_at,
                    )
                    session.add(second)
                    session.flush()
                    second_id = second.id
            accept(first)
            denied(
                (second_token, first[1], first[2], second_id),
                WorkspaceMemberAlreadyExistsError,
                "另一邀请不能覆盖已经生效的成员角色",
            )

            original_create = workspace_repository.create_or_restore_member

            def write_then_fail(*args, **kwargs):
                original_create(*args, **kwargs)
                raise RuntimeError("模拟成员写入后失败")

            for kwargs, label in [({}, "新增成员"), ({"target_role": "admin", "target_status": "removed"}, "恢复成员")]:
                case = fixture(**kwargs)
                before = snapshot(case)
                with patch.object(workspace_repository, "create_or_restore_member", side_effect=write_then_fail):
                    try:
                        accept(case)
                    except RuntimeError as error:
                        assert str(error) == "模拟成员写入后失败"
                    else:
                        raise AssertionError("预期模拟失败")
                check(snapshot(case) == before, f"{label}后失败，成员变化回滚且邀请仍未使用")
        finally:
            outer.rollback()

    with Session(engine) as session:
        remaining = [
            session.scalar(select(func.count()).select_from(User).where(User.id.in_(user_ids))),
            session.scalar(select(func.count()).select_from(Workspace).where(Workspace.id.in_(space_ids))),
            session.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id.in_(space_ids))),
            session.scalar(select(func.count()).select_from(Invitation).where(Invitation.workspace_id.in_(space_ids))),
        ]
        check(all(value == 0 for value in remaining), "测试账号、空间、成员和邀请全部回滚")
    print(f"接受邀请业务验证通过：{checked} 项")


if __name__ == "__main__":
    main()
