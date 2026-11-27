from uuid import UUID  # 用户和空间编号的类型

from sqlalchemy.orm import Session  # 数据库会话

from app.models.membership import Membership  # 空间成员模型
from app.models.workspace import Workspace  # 工作空间模型
from sqlalchemy import select  # 构造数据库查询
from sqlalchemy.engine import RowMapping  # 一行查询结果，可以按字段名称取值
from app.models.user import User  # 用户表，用来取得成员的邮箱
from typing import Literal  # 限定邀请授予的角色
from sqlalchemy.dialects.postgresql import insert  # PostgreSQL 专用插入，支持冲突处理


def create_workspace(session: Session,*,  name: str,owner_id: UUID) -> Workspace:
    workspace = Workspace(name=name, owner_id=owner_id)

    session.add(workspace)
    session.flush()

    return workspace

def create_owner_membership(session: Session,*, workspace_id: UUID, user_id: UUID) -> Membership:
    membership = Membership(workspace_id=workspace_id, user_id=user_id, role="owner")

    session.add(membership)
    session.flush()

    return membership

def list_workspaces_for_user(session: Session, *, user_id: UUID) -> list[Workspace]:
    """查询用户有效加入的、处于启用状态的工作空间。"""

    # 查询结果只返回 Workspace 对象。
    statement = select(Workspace)

    # 通过空间编号，把空间表与成员表关联起来。
    statement = statement.join(Membership, Membership.workspace_id == Workspace.id)

    # 只查询当前用户的有效成员关系，并排除已归档空间。
    statement = statement.where(Membership.user_id == user_id, Membership.status == "active", Workspace.status == "active")

    # 按创建时间排序；时间相同时按编号排序，保证顺序稳定。
    statement = statement.order_by(Workspace.created_at.asc(), Workspace.id.asc())

    # 执行查询，取得空间对象，并转换成普通 Python 列表。
    return list(session.scalars(statement).all())

def get_active_membership(session: Session, *, workspace_id: UUID, user_id: UUID) -> Membership | None:
    """查询用户在启用空间中的有效成员关系。"""

    # 本次要取得的是成员对象，其中包含 role（角色）。
    statement = select(Membership)

    # 关联空间表，以便同时检查空间是否启用。
    statement = statement.join(Workspace, Workspace.id == Membership.workspace_id)

    # 必须同时满足：指定空间、指定用户、成员有效、空间启用。
    statement = statement.where(
        Membership.workspace_id == workspace_id,
        Membership.user_id == user_id,
        Membership.status == "active",
        Workspace.status == "active",
    )

    # 找到返回成员对象，找不到返回 None。
    return session.scalar(statement)

def list_workspace_members(session: Session, *, workspace_id: UUID) -> list[RowMapping]:
    """查询指定空间中的有效成员及其邮箱。"""

    # 成员表提供编号、角色、加入时间；用户表提供邮箱。
    statement = select(Membership.user_id, User.email, Membership.role, Membership.created_at)

    # 将成员记录与对应的用户关联起来。
    statement = statement.join(User, User.id == Membership.user_id)

    # 只取当前空间的成员，排除已经被移除的成员。
    statement = statement.where(Membership.workspace_id == workspace_id, Membership.status == "active")

    # 按加入时间排列；时间相同时按用户编号排列，保证顺序稳定。
    statement = statement.order_by(Membership.created_at.asc(), Membership.user_id.asc())

    # mappings 将结果转换成可以通过字段名称读取的记录。
    return list(session.execute(statement).mappings().all())

def create_or_restore_member(session: Session, *, workspace_id: UUID, user_id: UUID, role: Literal["admin", "member"]) -> UUID | None:
    """新增或恢复成员；已经有效的成员保持不变。"""

    # 类型标注不会在运行时自动检查，因此这里明确拒绝 owner 等非法值。
    if role not in ("admin", "member"):
        raise ValueError("邀请角色只能是 admin 或 member")

    statement = insert(Membership).values(
        workspace_id=workspace_id,  # 加入的空间
        user_id=user_id,  # 接受邀请的用户
        role=role,  # 邀请授予的角色
        status="active",  # 成员关系生效
    )

    # 空间编号和用户编号相同，说明已经存在成员记录。
    statement = statement.on_conflict_do_update(
        index_elements=[Membership.workspace_id, Membership.user_id],
        set_={"role": role, "status": "active"},
        where=(Membership.status == "removed") & (Membership.role != "owner"),
    )

    # 新增或恢复成功时返回用户编号；已有有效成员时返回 None。
    statement = statement.returning(Membership.user_id)
    return session.scalar(statement)
