from uuid import UUID  # 用户编号类型

from sqlalchemy.orm import Session  # 数据库会话

from app.exceptions import AccountUnavailableError  # 账号不可用的业务异常
from app.repositories import user as user_repository  # 用户数据库操作
from app.repositories import workspace as workspace_repository  # 空间数据库操作
from app.schemas.workspace import WorkspaceCreate, WorkspaceRead, WorkspaceMemberRead
from app.exceptions import WorkspaceNotFoundError, WorkspacePermissionError
from app.models.membership import Membership  # 成员对象，包含用户在空间里的角色


def create_workspace(session:Session,data:WorkspaceCreate,*,owner_id:UUID) ->WorkspaceRead:
    """创建空间及所有者成员，任一步失败则整体回滚。"""
    # 开启事务：全部成功后提交；任何一步发生异常则整体回滚。
    with session.begin():
        # 根据所有者编号查询用户；找到返回用户对象，找不到返回 None
        owner = user_repository.get_user_by_id(session,owner_id)

        # 用户不存在，或者账号不是启用状态时，拒绝创建空间。
        if owner is None or owner.status != "active":
            raise AccountUnavailableError(f"用户 {owner_id} 不存在或已被禁用")

        # 创建空间：name 是空间名称，owner_id 是所有者的用户编号。
        workspace =workspace_repository.create_workspace(session,name=data.name,owner_id=owner_id)

        # 创建成员关系：将所有者加入刚创建的空间，仓储函数内部将角色固定为 owner。
        workspace_repository.create_owner_membership(session,workspace_id=workspace.id,user_id=owner_id)

        # 将数据库模型转换成 WorkspaceRead 响应对象，同时检查字段是否符合响应要求。
        result = WorkspaceRead.model_validate(workspace)

    # 离开 with 时已成功提交事务，再返回响应对象。
    return result

def list_workspaces(session: Session, *, user_id: UUID) -> list[WorkspaceRead]:
    """返回当前用户有效加入的工作空间。"""

    # 查询用户加入的启用空间；仓储层已过滤无效成员关系。
    workspaces = workspace_repository.list_workspaces_for_user(session, user_id=user_id)

    # 将每个数据库对象转换成接口响应对象。
    return [WorkspaceRead.model_validate(workspace) for workspace in workspaces]

def require_workspace_member(session: Session, *, workspace_id: UUID, user_id: UUID) -> Membership:
    """要求用户是启用空间中的有效成员。"""

    # 根据空间编号和用户编号，查找有效成员关系。
    membership = workspace_repository.get_active_membership(session, workspace_id=workspace_id, user_id=user_id)

    # 找不到有效成员关系时，拒绝继续访问。
    if membership is None:
        raise WorkspaceNotFoundError("工作空间不存在或不可访问")

    # 返回成员对象，供后续读取角色。
    return membership


def require_workspace_manager(session: Session, *, workspace_id: UUID, user_id: UUID) -> Membership:
    """要求用户是空间所有者或管理员。"""

    # 先检查成员资格，避免非成员直接进入角色判断。
    membership = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)

    # owner 是所有者，admin 是管理员；普通 member 不允许管理操作。
    if membership.role not in ("owner", "admin"):
        raise WorkspacePermissionError("需要工作空间管理员权限")

    return membership

def list_workspace_members(session: Session, *, workspace_id:UUID,user_id:UUID) -> list[WorkspaceMemberRead]:
    """返回指定空间中的有效成员及其邮箱。"""
    require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
    members = workspace_repository.list_workspace_members(session, workspace_id=workspace_id)
    return [WorkspaceMemberRead.model_validate(member) for member in members]

