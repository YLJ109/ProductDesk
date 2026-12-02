"""真实 PostgreSQL 与 ASGI 路由验证；登录身份为夹具，不测试登录流程。"""

from types import SimpleNamespace
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from app.common.web.dependencies import require_current_user
from app.common.web.exception_handlers import register_exception_handlers
from app.db import model_registry  # noqa: F401
from app.db.base import Base
from app.db.session import engine, get_db
from app.modules.auth.models.user import User
from app.modules.workspaces.api.workspaces import router
from app.modules.workspaces.models.audit import WorkspaceAuditLog
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.schemas.workspace import WorkspaceCreate
from app.modules.workspaces.services import workspace as service


def main():
    """随机 schema 隔离写入；最终只清理本次测试数据。"""
    schema = "p8_audit_query_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    isolated = engine.execution_options(schema_translate_map={None: schema})
    try:
        Base.metadata.create_all(isolated)
        owner, admin, member, outsider = [uuid4() for _ in range(4)]
        with Session(isolated) as session, session.begin():
            session.add_all(
                [
                    User(id=uid, email=f"{uid}@example.com", is_platform_admin=uid == outsider)
                    for uid in (owner, admin, member, outsider)
                ]
            )
        with Session(isolated) as session:
            wid = service.create_workspace(session, WorkspaceCreate(name="原名称"), owner_id=owner).id
            other = service.create_workspace(session, WorkspaceCreate(name="其他空间"), owner_id=outsider).id
            service.manage_workspace(session, workspace_id=wid, user_id=owner, name="新名称")
            service.manage_workspace(session, workspace_id=wid, user_id=owner, name="新名称")
        with Session(isolated) as session, session.begin():
            session.add_all(
                [
                    Membership(workspace_id=wid, user_id=admin, role="admin"),
                    Membership(workspace_id=wid, user_id=member, role="member"),
                ]
            )

        def fail_audit(connection, cursor, statement, parameters, context, executemany):
            """实际 INSERT 前注入故障。"""
            if statement.lstrip().startswith("INSERT INTO") and "workspace_audit_logs" in statement:
                raise RuntimeError("audit failure")

        event.listen(isolated, "before_cursor_execute", fail_audit)
        try:
            for action in (
                lambda s: service.create_workspace(s, WorkspaceCreate(name="失败创建"), owner_id=owner),
                lambda s: service.manage_workspace(s, workspace_id=wid, user_id=owner, name="失败改名"),
                lambda s: service.manage_workspace(s, workspace_id=wid, user_id=owner, delete=True),
            ):
                with Session(isolated) as session:
                    try:
                        action(session)
                    except RuntimeError as exc:
                        assert str(exc) == "audit failure"
                    else:
                        raise AssertionError("未触发审计故障")
        finally:
            event.remove(isolated, "before_cursor_execute", fail_audit)
        with Session(isolated) as session:
            assert len(session.scalars(select(Workspace)).all()) == 2
            record = session.get(Workspace, wid)
            assert record.name == "新名称" and record.status == "active" and record.deleted_at is None
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        register_exception_handlers(app)
        identity = SimpleNamespace(id=owner)

        def database():
            """每个请求独立会话，执行真实 SQL。"""
            with Session(isolated) as session:
                yield session

        app.dependency_overrides[get_db] = database
        app.dependency_overrides[require_current_user] = lambda: identity
        url = f"/api/v1/workspaces/{wid}/audits"
        with TestClient(app) as client:
            for uid, code in ((owner, 200), (admin, 200), (member, 403), (outsider, 404)):
                identity.id = uid
                response = client.get(url)
                assert response.status_code == code, response.text
            identity.id = owner
            response = client.get(url + "?page_size=1")
            assert response.headers["cache-control"] == "no-store"
            body = response.json()
            assert body["total"] == 2 and len(body["items"]) == 1
            assert set(body["items"][0]) == {"id", "actor_id", "target_id", "action", "created_at"}
            second = client.get(url + "?page_size=1&page=2").json()
            assert second["items"][0]["id"] != body["items"][0]["id"]
            assert client.get(url + "?page=99").json() == {"items": [], "total": 2}
            for query in ("page=0", "page_size=0", "page_size=101"):
                assert client.get(url + "?" + query).status_code == 422
            assert client.delete(url).status_code == 405
            assert client.get(f"/api/v1/workspaces/{other}/audits").status_code == 404
            with Session(isolated) as session:
                service.remove_member(session, workspace_id=wid, user_id=owner, target_user_id=admin)
            identity.id = admin
            assert client.get(url).status_code == 404
            with Session(isolated) as session:
                service.manage_workspace(session, workspace_id=wid, user_id=owner, delete=True)
            identity.id = owner
            assert client.get(url).status_code == 404
        with Session(isolated) as session:
            rows = session.scalars(select(WorkspaceAuditLog).where(WorkspaceAuditLog.workspace_id == wid)).all()
            assert len(rows) == 4
            assert {row.action for row in rows} == {
                "workspace.created",
                "workspace.renamed",
                "member.removed",
                "workspace.archived",
            }
        print("通过：生命周期三类回滚、权限/撤权/空间隔离、分页/白名单/只读/禁缓存、归档后历史保留")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次隔离 schema")


if __name__ == "__main__":
    main()
