"""平台管理员初始化业务。"""

from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.modules.auth.models.user import User
from app.modules.platform import repository
from app.modules.platform.models import PlatformAuditLog
from app.modules.platform.schemas import (
    PlatformAuditListResponse,
    PlatformAuditResponse,
    PlatformOverviewResponse,
    PlatformTaskListResponse,
    PlatformTaskResponse,
    PlatformUserListResponse,
    PlatformUserResponse,
    PlatformWorkspaceListResponse,
    PlatformWorkspaceResponse,
)


def bootstrap_admin(session: Session, user_id: UUID, reason: str) -> None:
    """串行初始化首个管理员，授权与审计原子提交。"""
    reason = reason.strip()
    if not reason or len(reason) > 500:
        raise ValueError("请填写 1～500 字的操作原因")

    with session.begin():
        # PostgreSQL 事务级咨询锁：同类初始化串行执行，事务结束自动释放。
        repository.lock_bootstrap(session)

        existing = repository.find_admin_id(session)
        if existing is not None:
            raise ValueError("已存在平台管理员，不能重复初始化")

        user = repository.get_user(session, user_id, lock=True)
        if user is None or user.status != "active" or not user.password_hash:
            raise ValueError("目标账号必须存在、处于启用状态且已设置密码")

        user.is_platform_admin = True
        user.session_version += 1

        repository.save_audit(
            session,
            PlatformAuditLog(
                actor_id=None,
                target_user_id=user_id,
                action="platform.bootstrap",
                reason=reason,
                changes={"is_platform_admin": {"before": False, "after": True}},
            ),
        )


def change_user_status(
    session: Session, actor_id: UUID, target_id: UUID, *, status: str, expected_version: int, reason: str
) -> User:
    """同事务检查权限、修改状态、撤销旧会话并记录审计。"""
    reason = reason.strip()
    if status not in {"active", "disabled"}:
        raise ValueError("账号状态无效")
    if expected_version < 1:
        raise ValueError("账号版本无效")
    if not reason or len(reason) > 500:
        raise ValueError("请填写 1～500 字的操作原因")

    with session.begin():
        # 固定加锁顺序，避免不同请求以相反顺序锁定账号。
        users = repository.lock_users(session, [actor_id, target_id])
        by_id = {user.id: user for user in users}
        actor = by_id.get(actor_id)
        target = by_id.get(target_id)

        if actor is None or actor.status != "active" or not actor.is_platform_admin:
            raise PermissionError("需要有效的平台管理员权限")
        if target is None:
            raise LookupError("账号不存在")
        if target.id == actor.id:
            raise ValueError("不能通过此入口修改自己的账号状态")
        if target.is_platform_admin:
            raise ValueError("此入口不允许修改平台管理员状态")
        if target.session_version != expected_version:
            raise ValueError("账号信息已变化，请刷新后重试")
        if target.status == status:
            return target

        previous = target.status
        target.status = status
        target.session_version += 1

        repository.save_audit(
            session,
            PlatformAuditLog(
                actor_id=actor.id,
                target_user_id=target.id,
                action="user.status",
                reason=reason,
                changes={"status": {"before": previous, "after": status}},
            ),
        )
        return target


def get_platform_overview(session: Session) -> PlatformOverviewResponse:
    """组织读取事务与响应字段白名单。"""
    with session.begin():
        total, active, disabled = repository.get_platform_overview(session)
    return PlatformOverviewResponse(users_total=total, users_active=active, users_disabled=disabled)


def list_platform_users(session: Session, page: int, page_size: int, **filters) -> PlatformUserListResponse:
    """组织读取事务与响应字段白名单。"""
    with session.begin():
        total, users = repository.list_platform_users(session, page, page_size, **filters)
        items = [PlatformUserResponse.model_validate(user) for user in users]
    return PlatformUserListResponse(items=items, total=total)


def list_platform_workspaces(session: Session, page: int, page_size: int, **filters) -> PlatformWorkspaceListResponse:
    """组织读取事务与响应字段白名单。"""
    with session.begin():
        total, spaces = repository.list_platform_workspaces(session, page, page_size, **filters)
        items = [PlatformWorkspaceResponse.model_validate(space) for space in spaces]
    return PlatformWorkspaceListResponse(items=items, total=total)


def list_platform_tasks(
    session: Session, page: int, page_size: int, kind: Literal["document", "agent"], **filters
) -> PlatformTaskListResponse:
    """组织读取事务与响应字段白名单。"""
    with session.begin():
        total, tasks = repository.list_platform_tasks(session, page, page_size, kind, **filters)
        items = [PlatformTaskResponse.model_validate(task) for task in tasks]
    return PlatformTaskListResponse(kind=kind, items=items, total=total)


def list_platform_audits(session: Session, page: int, page_size: int, **filters) -> PlatformAuditListResponse:
    """在读取事务内转换响应，避免返回完整数据库对象。"""
    with session.begin():
        total, records = repository.list_platform_audits(session, page, page_size, **filters)
        items = [PlatformAuditResponse.model_validate(record) for record in records]
    return PlatformAuditListResponse(items=items, total=total)
