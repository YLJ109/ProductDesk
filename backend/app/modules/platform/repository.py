"""平台数据访问、行锁与审计保存；不提交事务。"""

from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.common.query import text_filter
from app.modules.agent.models import AgentRun
from app.modules.auth.models.user import User
from app.modules.knowledge.models.job import Job
from app.modules.platform.models import ModelConfiguration, PlatformAuditLog
from app.modules.workspaces.models.workspace import Workspace


def get_platform_overview(session: Session) -> tuple[int, int, int]:
    """读取数据，由服务管理事务。"""
    total, active, disabled = session.execute(
        select(
            func.count(User.id),
            func.count(User.id).filter(User.status == "active"),
            func.count(User.id).filter(User.status == "disabled"),
        )
    ).one()
    return total, active, disabled


def list_platform_users(
    session: Session, page: int, page_size: int, q: str = "", status: str = ""
) -> tuple[int, Sequence[User]]:
    """先在同一查询筛选，再统计与分页。"""
    query = select(User).where(text_filter(q, User.email, User.id))
    if status:
        query = query.where(User.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(User.created_at.desc(), User.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return total, rows


def list_platform_workspaces(
    session: Session, page: int, page_size: int, q: str = "", status: str = ""
) -> tuple[int, Sequence[Workspace]]:
    """先在同一查询筛选，再统计与分页。"""
    query = (
        select(Workspace)
        .where(text_filter(q, Workspace.name, Workspace.id, Workspace.owner_id))
        .where(Workspace.deleted_at.is_(None))
    )
    if status:
        query = query.where(Workspace.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(Workspace.created_at.desc(), Workspace.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return total, rows


def list_platform_tasks(
    session: Session, page: int, page_size: int, kind: Literal["document", "agent"], q: str = "", status: str = ""
):
    """先在同一查询筛选，再统计与分页。"""
    model = Job if kind == "document" else AgentRun
    query = select(model).where(text_filter(q, model.id, model.workspace_id))
    if status:
        query = query.where(model.status == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(model.created_at.desc(), model.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return total, rows


def lock_bootstrap(session: Session) -> None:
    """首次初始化串行执行，锁随事务释放。"""
    session.execute(text("SELECT pg_advisory_xact_lock(1346651205, 8)"))


def find_admin_id(session: Session) -> UUID | None:
    """保留禁用管理员，防止绕过初始化限制。"""
    return session.scalar(select(User.id).where(User.is_platform_admin.is_(True)).limit(1))


def get_user(session: Session, user_id: UUID, *, lock: bool = False) -> User | None:
    """刷新身份，写入时锁定目标。"""
    if lock:
        return session.get(User, user_id, with_for_update=True, populate_existing=True)
    return session.get(User, user_id, populate_existing=True)


def lock_users(session: Session, ids: list[UUID]) -> Sequence[User]:
    """按 UUID 固定顺序锁定账号。"""
    return session.scalars(
        select(User)
        .where(User.id.in_(ids))
        .order_by(User.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()


def save_audit(session: Session, audit: PlatformAuditLog) -> None:
    """审计与账号修改刷入当前事务，不提交。"""
    session.add(audit)
    session.flush()


def list_platform_audits(
    session: Session, page: int, page_size: int, q: str = "", status: str = ""
) -> tuple[int, Sequence[PlatformAuditLog]]:
    """先在同一查询筛选，再统计与分页。"""
    query = select(PlatformAuditLog).where(
        text_filter(q, PlatformAuditLog.reason, PlatformAuditLog.actor_id, PlatformAuditLog.target_user_id)
    )
    if status:
        query = query.where(PlatformAuditLog.action == status)
    total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = session.scalars(
        query.order_by(PlatformAuditLog.created_at.desc(), PlatformAuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return total, rows


def get_model_configuration(session: Session, *, lock: bool = False) -> ModelConfiguration | None:
    """配置初次保存串行化，锁随调用方事务结束。"""
    if lock:
        session.execute(text("SELECT pg_advisory_xact_lock(1346651205, 9)"))
    return session.get(ModelConfiguration, 1, with_for_update=lock, populate_existing=True)
