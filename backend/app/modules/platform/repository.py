"""平台数据访问、行锁与审计保存；不提交事务。"""

from collections.abc import Sequence
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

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


def list_platform_users(session: Session, page: int, page_size: int) -> tuple[int, Sequence[User]]:
    """读取数据，由服务管理事务。"""
    total = session.scalar(select(func.count(User.id))) or 0
    users = session.scalars(
        select(User).order_by(User.created_at.desc(), User.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return total, users


def list_platform_workspaces(session: Session, page: int, page_size: int) -> tuple[int, Sequence[Workspace]]:
    """读取数据，由服务管理事务。"""
    condition = Workspace.deleted_at.is_(None)
    total = session.scalar(select(func.count(Workspace.id)).where(condition)) or 0
    spaces = session.scalars(
        select(Workspace)
        .where(condition)
        .order_by(Workspace.created_at.desc(), Workspace.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return total, spaces


def list_platform_tasks(session: Session, page: int, page_size: int, kind: Literal["document", "agent"]):
    """读取数据，由服务管理事务。"""
    model = Job if kind == "document" else AgentRun
    total = session.scalar(select(func.count(model.id))) or 0
    tasks = session.scalars(
        select(model).order_by(model.created_at.desc(), model.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return total, tasks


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


def list_platform_audits(session: Session, page: int, page_size: int) -> tuple[int, Sequence[PlatformAuditLog]]:
    """按时间和编号稳定分页，不修改审计记录。"""
    total = session.scalar(select(func.count(PlatformAuditLog.id))) or 0
    records = session.scalars(
        select(PlatformAuditLog)
        .order_by(PlatformAuditLog.created_at.desc(), PlatformAuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return total, records


def get_model_configuration(session: Session, *, lock: bool = False) -> ModelConfiguration | None:
    """配置初次保存串行化，锁随调用方事务结束。"""
    if lock:
        session.execute(text("SELECT pg_advisory_xact_lock(1346651205, 9)"))
    return session.get(ModelConfiguration, 1, with_for_update=lock, populate_existing=True)
