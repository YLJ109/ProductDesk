from datetime import datetime  # 日期时间类型
from typing import Literal  # 将字段限制为指定的几个值
from uuid import UUID  # UUID 编号类型

from pydantic import BaseModel, ConfigDict, Field


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)


class WorkspaceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    current_role: Literal["owner", "admin", "member"] | None = None
    owner_id: UUID
    status: Literal["active", "archived"]
    created_at: datetime
    updated_at: datetime


class WorkspaceMemberRead(BaseModel):
    """空间成员列表中的一条记录。"""

    user_id: UUID  # 用户编号，后续修改角色、移除成员时使用
    email: str  # 用户邮箱，方便管理员识别成员
    role: Literal["owner", "admin", "member"]  # 所有者、管理员、普通成员
    created_at: datetime  # 成员关系的创建时间


class WorkspaceMemberRoleUpdate(BaseModel):
    """修改空间成员角色时提交的数据。"""

    model_config = ConfigDict(extra="forbid")  # 拒绝额外字段，不能擅自修改用户或空间编号

    role: Literal["admin", "member"]  # 修改后的角色，不允许通过此接口设置 owner


class WorkspaceTransfer(BaseModel):
    """所有权只可转交给当前有效成员。"""

    model_config = ConfigDict(extra="forbid")
    target_user_id: UUID


class WorkspaceAuditRead(BaseModel):
    """只读审计元数据，不返回自由 JSON 变更内容。"""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    actor_id: UUID
    target_id: UUID
    action: str
    created_at: datetime


class WorkspaceAuditList(BaseModel):
    """空间审计分页结果。"""

    items: list[WorkspaceAuditRead]
    total: int
