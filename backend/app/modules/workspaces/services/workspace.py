from uuid import UUID  # 用户编号类型

from sqlalchemy.orm import Session  # 数据库会话

from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.auth.repositories import user as user_repository  # 用户数据库操作
from app.modules.workspaces.exceptions import (
    WorkspaceMemberNotFoundError,
    WorkspaceNotFoundError,
    WorkspaceOwnerProtectedError,
    WorkspacePermissionError,
)
from app.modules.workspaces.models.membership import Membership  # 成员对象，包含用户在空间里的角色
from app.modules.workspaces.repositories import workspace as workspace_repository  # 空间数据库操作
from app.modules.workspaces.schemas.workspace import (
    WorkspaceCreate,
    WorkspaceMemberRead,
    WorkspaceMemberRoleUpdate,  # 修改角色的请求格式
    WorkspaceRead,
)


def create_workspace(session: Session, data: WorkspaceCreate, *, owner_id: UUID) -> WorkspaceRead:
    """创建空间及所有者成员，任一步失败则整体回滚。"""
    with session.begin():
        owner = user_repository.get_user_by_id(session, owner_id)

        if owner is None or owner.status != "active":
            raise AccountUnavailableError(f"用户 {owner_id} 不存在或已被禁用")

        # 创建空间：name 是空间名称，owner_id 是所有者的用户编号。
        workspace = workspace_repository.create_workspace(session, name=data.name, owner_id=owner_id)

        # 创建成员关系：将所有者加入刚创建的空间，仓储函数内部将角色固定为 owner。
        workspace_repository.create_owner_membership(session, workspace_id=workspace.id, user_id=owner_id)

        result = WorkspaceRead.model_validate(workspace)

    return result


def list_workspaces(session: Session, *, user_id: UUID) -> list[WorkspaceRead]:
    """返回当前用户有效加入的工作空间。"""

    workspaces = workspace_repository.list_workspaces_for_user(session, user_id=user_id)

    return [WorkspaceRead.model_validate(workspace) for workspace in workspaces]


def require_workspace_member(session: Session, *, workspace_id: UUID, user_id: UUID) -> Membership:
    """要求用户是启用空间中的有效成员。"""

    membership = workspace_repository.get_active_membership(session, workspace_id=workspace_id, user_id=user_id)

    if membership is None:
        raise WorkspaceNotFoundError("工作空间不存在或不可访问")

    return membership


def require_workspace_manager(session: Session, *, workspace_id: UUID, user_id: UUID) -> Membership:
    """要求用户是空间所有者或管理员。"""

    # 先检查成员资格，避免非成员直接进入角色判断。
    membership = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)

    # owner 是所有者，admin 是管理员；普通 member 不允许管理操作。
    if membership.role not in ("owner", "admin"):
        raise WorkspacePermissionError("需要工作空间管理员权限")

    return membership


def list_workspace_members(session: Session, *, workspace_id: UUID, user_id: UUID) -> list[WorkspaceMemberRead]:
    """返回指定空间中的有效成员及其邮箱。"""
    require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
    members = workspace_repository.list_workspace_members(session, workspace_id=workspace_id)
    return [WorkspaceMemberRead.model_validate(member) for member in members]


def update_member_role(
    session: Session, data: WorkspaceMemberRoleUpdate, *, workspace_id: UUID, user_id: UUID, target_user_id: UUID
) -> WorkspaceMemberRead:
    """由所有者修改有效成员的角色，禁止修改所有者。"""

    with session.begin():
        # 先锁空间，后续权限检查与角色更新都在同一个事务中。
        workspace = workspace_repository.get_workspace_for_update(session, workspace_id=workspace_id)

        if workspace is None or workspace.status != "active":
            raise WorkspaceNotFoundError("工作空间不存在或不可访问")

        # user_id 是操作者；先确认他是有效成员，再判断是否为所有者。
        operator = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)

        if operator.role != "owner" or workspace.owner_id != user_id:
            raise WorkspacePermissionError("只有空间所有者可以修改成员角色")

        # target_user_id 是被修改的成员，与操作者编号分开。
        target = workspace_repository.get_active_membership(session, workspace_id=workspace_id, user_id=target_user_id)

        if target is None:
            raise WorkspaceMemberNotFoundError("目标成员不存在或已被移除")

        # 同时核对成员角色和空间所有者编号，防止误改所有者。
        if target.role == "owner" or workspace.owner_id == target_user_id:
            raise WorkspaceOwnerProtectedError("不能修改空间所有者的角色")

        updated_id = workspace_repository.update_member_role(
            session, workspace_id=workspace_id, user_id=target_user_id, role=data.role
        )

        if updated_id is None:
            raise WorkspaceMemberNotFoundError("目标成员不存在或已被移除")

        user = user_repository.get_user_by_id(session, target_user_id)

        if user is None:
            raise WorkspaceMemberNotFoundError("目标成员账号不存在")

        # 成员表提供角色和加入时间，用户表提供邮箱。
        result = WorkspaceMemberRead(
            user_id=target_user_id, email=user.email, role=data.role, created_at=target.created_at
        )

    return result


def remove_member(session: Session, *, workspace_id: UUID, user_id: UUID, target_user_id: UUID) -> None:
    """按管理权限移除成员，禁止移除所有者。"""

    # user_id：当前操作者；target_user_id：要移除的成员。
    with session.begin():
        # 与邀请、角色修改保持一致，先锁空间，再检查权限。
        workspace = workspace_repository.get_workspace_for_update(session, workspace_id=workspace_id)

        if workspace is None or workspace.status != "active":
            raise WorkspaceNotFoundError("工作空间不存在或不可访问")

        operator = require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)

        target = workspace_repository.get_active_membership(session, workspace_id=workspace_id, user_id=target_user_id)

        if target is None:
            raise WorkspaceMemberNotFoundError("目标成员不存在或已被移除")

        # 同时检查角色和所有者编号，防止误移除所有者。
        if target.role == "owner" or workspace.owner_id == target_user_id:
            raise WorkspaceOwnerProtectedError("不能移除空间所有者")

        is_owner = operator.role == "owner" and workspace.owner_id == user_id

        # 所有者可移除其他成员；管理员只能移除普通成员。
        if not is_owner and not (operator.role == "admin" and target.role == "member"):
            raise WorkspacePermissionError("只有所有者能移除管理员，管理员只能移除普通成员")

        # 只将成员关系标记为 removed，不删除用户账号。
        removed_id = workspace_repository.remove_member(session, workspace_id=workspace_id, user_id=target_user_id)

        if removed_id is None:
            raise WorkspaceMemberNotFoundError("目标成员不存在或已被移除")
