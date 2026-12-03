from datetime import datetime  # 日期时间
from typing import Literal  # 限制字段只能取指定值
from uuid import UUID  # UUID 编号

from pydantic import BaseModel, ConfigDict, EmailStr


class InvitationCreate(BaseModel):
    """创建邀请时，前端提交的数据。"""

    model_config = ConfigDict(
        extra="forbid",  # 拒绝额外字段，不能偷偷指定邀请人或空间
        str_strip_whitespace=True,  # 去掉输入内容首尾的空白
    )

    email: EmailStr  # 受邀邮箱，同时检查邮箱格式
    role: Literal["admin", "member"] = "member"  # 默认邀请为普通成员


class InvitationRead(BaseModel):
    """创建邀请后，返回的邀请信息。"""

    model_config = ConfigDict(from_attributes=True)  # 允许从数据库对象读取字段

    id: UUID  # 邀请记录编号
    workspace_id: UUID  # 邀请加入的空间编号
    email: EmailStr  # 受邀邮箱
    role: Literal["admin", "member"]  # 接受后获得的角色
    expires_at: datetime  # 邀请失效时间
    accepted_at: datetime | None  # 接受时间；尚未接受时为空
    created_at: datetime  # 邀请创建时间


class InvitationManagementRead(InvitationRead):
    """不返回凭证或摘要，只提供可管理状态。"""

    revoked_at: datetime | None = None


class InvitationPage(BaseModel):
    """管理邀请分页，不暴露邀请凭证。"""

    items: list[InvitationManagementRead]
    total: int
    page: int
    page_size: int
