"""真实隔离数据库验证退出、转移和邀请审计；邮件使用替身。"""

import json
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401
from app.db.base import Base
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.workspaces.exceptions import InvitationInvalidError, WorkspaceOwnerProtectedError
from app.modules.workspaces.models.audit import WorkspaceAuditLog
from app.modules.workspaces.models.invitation import Invitation
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.schemas.invitation import InvitationCreate
from app.modules.workspaces.services import invitation as invitations
from app.modules.workspaces.services import workspace as workspaces


def main():
    """随机 schema 中建夹具，所有测试结束后清理，禁止发送真实邮件。"""
    schema = "p8_lifecycle_audit_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated = engine.execution_options(schema_translate_map={None: schema})
    try:
        Base.metadata.create_all(isolated)
        owner, member, guest, wid = [uuid4() for _ in range(4)]
        email = "audit-guest@example.com"
        with Session(isolated) as session, session.begin():
            session.add_all(
                [
                    User(id=owner, email="audit-owner@example.com", password_hash="test"),
                    User(id=member, email="audit-member@example.com", password_hash="test"),
                    User(id=guest, email=email, password_hash="test"),
                ]
            )
            session.flush()
            session.add(Workspace(id=wid, name="隔离审计", owner_id=owner))
            session.flush()
            session.add_all(
                [
                    Membership(workspace_id=wid, user_id=owner, role="owner"),
                    Membership(workspace_id=wid, user_id=member, role="member"),
                ]
            )
        scope = dict(workspace_id=wid, user_id=owner)
        data = InvitationCreate(email=email, role="member")

        def fail_audit(connection, cursor, statement, parameters, context, executemany):
            """注入审计 INSERT 故障，保留真实数据库事务路径。"""
            if statement.lstrip().startswith("INSERT INTO") and "workspace_audit_logs" in statement:
                raise RuntimeError("audit failure")

        def failed(action):
            """要求业务异常传出，Session 退出后可从新事务检查回滚。"""
            event.listen(isolated, "before_cursor_execute", fail_audit)
            try:
                with Session(isolated) as session:
                    try:
                        action(session)
                    except RuntimeError as exc:
                        assert str(exc) == "audit failure"
                    else:
                        raise AssertionError("未触发审计写入失败")
            finally:
                event.remove(isolated, "before_cursor_execute", fail_audit)

        failed(lambda s: workspaces.leave_workspace(s, workspace_id=wid, user_id=member))
        failed(lambda s: workspaces.transfer_workspace(s, target_user_id=member, **scope))
        failed(lambda s: invitations.create_invitation(s, data, **scope))
        with Session(isolated) as session:
            assert session.get(Workspace, wid).owner_id == owner
            assert session.get(Membership, (wid, member)).status == "active"
            assert session.get(Membership, (wid, member)).role == "member"
            assert session.get(Membership, (wid, owner)).role == "owner"
            assert not session.scalars(select(Invitation)).all()
            assert not session.scalars(select(WorkspaceAuditLog)).all()
            session.rollback()
            try:
                workspaces.leave_workspace(session, **scope)
            except WorkspaceOwnerProtectedError:
                pass
            else:
                raise AssertionError("所有者退出未被拒绝")
        with Session(isolated) as session:
            first, old_token = invitations.create_invitation(session, data, **scope)
        failed(lambda s: invitations.create_invitation(s, data, **scope))
        failed(lambda s: invitations.revoke_invitation(s, invitation_id=first.id, **scope))
        failed(lambda s: invitations.accept_invitation(s, old_token, user_id=guest))
        with Session(isolated) as session:
            assert session.get(Invitation, first.id).revoked_at is None
            assert session.get(Invitation, first.id).accepted_at is None
            assert session.get(Membership, (wid, guest)) is None
            assert len(session.scalars(select(Invitation)).all()) == 1
        # 重发使用实际业务路径，邮件替身读取链接，但不会输出凭证。
        with patch.object(invitations.mailer, "send_workspace_invitation") as mail:
            with Session(isolated) as session:
                second = invitations.resend_invitation(session, invitation_id=first.id, **scope)
            token = mail.call_args.kwargs["invitation_url"].rsplit("/", 1)[1]
            assert mail.call_count == 1
        with Session(isolated) as session:
            try:
                invitations.accept_invitation(session, old_token, user_id=guest)
            except InvitationInvalidError:
                pass
            else:
                raise AssertionError("旧凭证仍可使用")
            invitations.accept_invitation(session, token, user_id=guest)
            try:
                invitations.accept_invitation(session, token, user_id=guest)
            except InvitationInvalidError:
                pass
            else:
                raise AssertionError("邀请重复接受")
            workspaces.leave_workspace(session, workspace_id=wid, user_id=guest)
            third, _ = invitations.create_invitation(session, data, **scope)
            invitations.revoke_invitation(session, invitation_id=third.id, **scope)
            invitations.revoke_invitation(session, invitation_id=third.id, **scope)
        # 邮件失败不撤销已提交邀请，也不能伪造送达审计。
        with patch.object(invitations.mailer, "send_workspace_invitation", side_effect=RuntimeError("mail failed")):
            with Session(isolated) as session:
                try:
                    invitations.send_invitation(session, data, **scope)
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("邮件故障未传出")
        with Session(isolated) as session:
            workspaces.transfer_workspace(session, target_user_id=member, **scope)
        with Session(isolated) as session:
            rows = session.scalars(select(WorkspaceAuditLog).order_by(WorkspaceAuditLog.created_at)).all()
            assert len(rows) == 9, [row.action for row in rows]
            assert all(row.workspace_id == wid for row in rows)
            accepted = [row for row in rows if row.action == "invitation.accepted"]
            assert len(accepted) == 1 and accepted[0].actor_id == guest and accepted[0].target_id == second.id
            revoked = [row for row in rows if row.action == "invitation.revoked"]
            assert len(revoked) == 2 and {row.changes["reason"] for row in revoked} == {"manual", "replaced"}
            transfer = next(row for row in rows if row.action == "workspace.owner_transferred")
            assert transfer.changes["target_role"] == {"before": "member", "after": "owner"}
            assert session.get(Workspace, wid).owner_id == member
            assert session.get(Membership, (wid, owner)).role == "admin"
            assert session.get(Membership, (wid, member)).role == "owner"
            assert len(session.scalars(select(Invitation)).all()) == 4
            payload = json.dumps([row.changes for row in rows])
            assert email not in payload and old_token not in payload and token not in payload
            assert "token_digest" not in payload
        print("通过：退出/转移、邀请创建/替换/撤销/接受、重复操作、六类失败回滚、邮件失败与脱敏")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次隔离 schema")


if __name__ == "__main__":
    main()
