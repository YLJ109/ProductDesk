"""在随机 PostgreSQL schema 验证成员审计和真实事务回滚。"""

from importlib import import_module
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401
from app.db.base import Base
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.workspaces.exceptions import WorkspaceNotFoundError, WorkspacePermissionError
from app.modules.workspaces.models.audit import WorkspaceAuditLog
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.schemas.workspace import WorkspaceMemberRoleUpdate
from app.modules.workspaces.services.workspace import remove_member, update_member_role


def main():
    """仅写入本次随机 schema；最终精确删除该测试 schema。"""
    schema = "p8_member_audit_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated = engine.execution_options(schema_translate_map={None: schema})
    try:
        tables = [t for t in Base.metadata.sorted_tables if t.name != "workspace_audit_logs"]
        Base.metadata.create_all(isolated, tables=tables)
        migration = import_module("migrations.versions.b596e23fb748_workspace_audit")
        with engine.begin() as connection:
            connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
        owner, member, outsider, wid, other = [uuid4() for _ in range(5)]
        with Session(isolated) as session, session.begin():
            session.add_all([User(id=uid, email=f"{uid}@example.com") for uid in (owner, member, outsider)])
            session.flush()
            session.add_all(
                [
                    Workspace(id=wid, name="审计验收", owner_id=owner),
                    Workspace(id=other, name="其他空间", owner_id=outsider),
                ]
            )
            session.flush()
            session.add_all(
                [
                    Membership(workspace_id=wid, user_id=owner, role="owner"),
                    Membership(workspace_id=wid, user_id=member, role="member"),
                    Membership(workspace_id=other, user_id=outsider, role="owner"),
                ]
            )
        scope = dict(workspace_id=wid, user_id=owner, target_user_id=member)
        with Session(isolated) as session:
            update_member_role(session, WorkspaceMemberRoleUpdate(role="admin"), **scope)
            update_member_role(session, WorkspaceMemberRoleUpdate(role="admin"), **scope)
        with Session(isolated) as session:
            rows = session.scalars(select(WorkspaceAuditLog)).all()
            assert len(rows) == 1 and rows[0].changes == {"role": {"before": "member", "after": "admin"}}
        for actor, expected in ((member, WorkspacePermissionError), (outsider, WorkspaceNotFoundError)):
            with Session(isolated) as session:
                try:
                    update_member_role(session, WorkspaceMemberRoleUpdate(role="member"), **dict(scope, user_id=actor))
                except expected:
                    pass
                else:
                    raise AssertionError("未授权改权成功")

        def fail_audit(connection, cursor, statement, parameters, context, executemany):
            """让实际审计 INSERT 失败，验证先执行的业务 UPDATE 回滚。"""
            if statement.lstrip().startswith("INSERT INTO") and "workspace_audit_logs" in statement:
                raise RuntimeError("injected audit failure")

        event.listen(isolated, "before_cursor_execute", fail_audit)
        try:
            for action in (
                lambda s: remove_member(s, **scope),
                lambda s: update_member_role(s, WorkspaceMemberRoleUpdate(role="member"), **scope),
            ):
                with Session(isolated) as session:
                    try:
                        action(session)
                    except RuntimeError as exc:
                        assert str(exc) == "injected audit failure"
                    else:
                        raise AssertionError("未触发审计故障")
        finally:
            event.remove(isolated, "before_cursor_execute", fail_audit)
        with Session(isolated) as session:
            target = session.get(Membership, (wid, member))
            assert target.status == "active" and target.role == "admin"
            assert len(session.scalars(select(WorkspaceAuditLog)).all()) == 1
        with Session(isolated) as session:
            remove_member(session, **scope)
        with Session(isolated) as session, session.begin():
            session.delete(session.get(Membership, (wid, member)))
        with Session(isolated) as session:
            rows = session.scalars(select(WorkspaceAuditLog)).all()
            assert len(rows) == 2
            assert all(row.workspace_id == wid and row.actor_id == owner and row.target_id == member for row in rows)
            assert {row.action for row in rows} == {"member.role_changed", "member.removed"}
        print("通过：实际迁移、前值快照、无变化去重、权限/空间隔离、两类失败回滚、删除成员后历史保留")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次隔离 schema")


if __name__ == "__main__":
    main()
