from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.core.prompts import get_prompt


class TicketDraftCreate(BaseModel):
    """创建草稿需要的数据，身份由服务端另外提供。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: UUID = Field(description=get_prompt("field_ticket_draft_create_product_id"))
    subject: str = Field(min_length=1, max_length=100, description=get_prompt("field_ticket_draft_create_subject"))
    description: str = Field(
        min_length=1, max_length=2000, description=get_prompt("field_ticket_draft_create_description")
    )
    evidence_ids: list[UUID] = Field(
        default_factory=list, max_length=10, description=get_prompt("field_ticket_draft_create_evidence_ids")
    )


class TicketDraftSaved(BaseModel):
    """保存结果，以及从数据库读取的产品信息。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID  # 草稿编号
    version: int  # 草稿版本
    expires_at: datetime  # 确认截止时间
    product_name: str  # 产品名称，不能由模型指定
    product_sku: str  # 产品编号


class TicketDraftAction(BaseModel):
    """确认或取消时，只提交用户看到的草稿版本。"""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class TicketRead(BaseModel):
    """正式建单结果。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_draft_id: UUID
    subject: str
    status: Literal["open", "processing", "closed"]
    created_at: datetime


class TicketDraftActionResult(BaseModel):
    """取消草稿后的当前状态。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    version: int
    status: Literal["pending", "confirmed", "cancelled"]


class TicketActivityRead(BaseModel):
    """记录实际操作者、处理状态和备注。"""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    actor_id: UUID
    actor_label: str = "人员不可用"
    status: str
    note: str
    created_at: datetime


class TicketDetail(TicketRead):
    """列表和详情共用安全业务字段。"""

    workspace_id: UUID
    knowledge_base_id: UUID
    created_by: UUID
    product_id: UUID
    description: str
    customer_reference: str | None = None
    priority: Literal["low", "normal", "high", "urgent"] = "normal"
    due_at: datetime | None = None
    assigned_to: UUID | None = None
    assignee_label: str = "未分配"
    activities_next_cursor: str | None = None
    version: int
    resolution_note: str | None = None
    updated_at: datetime
    activities: list[TicketActivityRead] = Field(default_factory=list)


class TicketPage(BaseModel):
    """可访问工单的分页响应。"""

    items: list[TicketDetail]
    total: int = Field(ge=0)


class TicketUpdate(BaseModel):
    """版本号防止两个处理人覆盖彼此结果。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    customer_reference: str | None = Field(default=None, max_length=100)
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    due_at: AwareDatetime | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=100)
    version: int = Field(ge=1)
    status: Literal["open", "processing", "closed"] | None = None
    assigned_to: UUID | None = None
    note: str = Field(default="", max_length=2000)


class TicketActivityPage(BaseModel):
    """最新在前，以最后一条记录的时间和编号继续读取。"""

    items: list[TicketActivityRead]
    next_cursor: str | None = None
