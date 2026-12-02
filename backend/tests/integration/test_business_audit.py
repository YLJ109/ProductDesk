"""真实事务验证业务与审计共同提交、共同回滚。"""

from uuid import uuid4

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
def isolated():
    """每个用例使用独立 schema，不删除用户业务记录。"""
    from sqlalchemy import text
    from sqlalchemy.orm import Session

    from app.db import model_registry  # noqa: F401
    from app.db.base import Base
    from app.db.session import engine
    from app.modules.auth.models.user import User
    from app.modules.workspaces.models.membership import Membership
    from app.modules.workspaces.models.workspace import Workspace

    schema = "audit_test_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    database = engine.execution_options(schema_translate_map={None: schema})
    try:
        Base.metadata.create_all(database)
        uid, wid = uuid4(), uuid4()
        with Session(database) as session, session.begin():
            session.add(User(id=uid, email=f"{uid}@example.invalid"))
            session.flush()
            session.add(Workspace(id=wid, owner_id=uid, name="audit fixture"))
            session.flush()
            session.add(Membership(workspace_id=wid, user_id=uid, role="owner"))
        yield database, dict(workspace_id=wid, user_id=uid)
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))


@pytest.mark.parametrize("fail", [False, True])
def test_product_create_audit_is_atomic(isolated, fail):
    """审计 INSERT 故障不能留下已创建产品。"""
    from sqlalchemy import event, func, select
    from sqlalchemy.orm import Session

    from app.modules.products.models.product import Product
    from app.modules.products.schemas.product import ProductCreate
    from app.modules.products.services.product import create_product
    from app.modules.workspaces.models.audit import WorkspaceAuditLog

    engine, scope = isolated

    def reject(connection, cursor, statement, parameters, context, executemany):
        if fail and statement.lstrip().startswith("INSERT INTO") and "workspace_audit_logs" in statement:
            raise RuntimeError("audit unavailable")

    event.listen(engine, "before_cursor_execute", reject)
    try:
        with Session(engine) as session:
            if fail:
                with pytest.raises(RuntimeError, match="audit unavailable"):
                    create_product(session, ProductCreate(sku="A1", name="fixture"), **scope)
            else:
                create_product(session, ProductCreate(sku="A1", name="fixture"), **scope)
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(Product)) == int(not fail)
            assert session.scalar(select(func.count()).select_from(WorkspaceAuditLog)) == int(not fail)
    finally:
        event.remove(engine, "before_cursor_execute", reject)


def test_knowledge_rename_noop_and_delete(isolated):
    """同名不增审计；删除和创建均保留身份快照。"""
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseCreate
    from app.modules.knowledge.services.knowledge_base import create_knowledge_base
    from app.modules.knowledge.services.management import manage_resource
    from app.modules.workspaces.models.audit import WorkspaceAuditLog

    engine, scope = isolated
    with Session(engine) as session:
        base = create_knowledge_base(session, KnowledgeBaseCreate(name="fixture", visibility="workspace"), **scope)
        manage_resource(session, **scope, knowledge_base_id=base.id, name="fixture")
        manage_resource(session, **scope, knowledge_base_id=base.id, name="renamed")
        manage_resource(session, **scope, knowledge_base_id=base.id, delete=True)
    with Session(engine) as session:
        records = list(session.scalars(select(WorkspaceAuditLog).order_by(WorkspaceAuditLog.created_at)))
        assert [row.action for row in records] == [
            "knowledge_base.created",
            "knowledge_base.renamed",
            "knowledge_base.deleted",
        ]
        assert all(row.actor_id == scope["user_id"] for row in records)
        assert all("fixture" not in str(row.changes) for row in records)
