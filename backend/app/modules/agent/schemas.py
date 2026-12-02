from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.core.prompts import get_prompt

# 复用售后模块的输入模型，不再重复定义相同字段。
from app.modules.tickets.schemas import TicketDraftCreate as PrepareTicketInput
from app.modules.tickets.schemas import TicketRead


class AgentRequest(BaseModel):
    """用户发送给 Agent 的问题。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(
        min_length=1,
        max_length=get_settings().chat_input_max_chars,
        description=get_prompt("field_agent_request_question"),
    )


class TicketDraft(PrepareTicketInput):
    """返回已保存草稿的内容和确认所需信息。"""

    id: UUID  # 已保存的草稿编号
    version: int  # 后续确认必须携带此版本
    expires_at: datetime  # 后续确认由服务器检查是否过期

    status: Literal["draft"] = "draft"  # 保存草稿不等于创建售后单
    product_name: str
    product_sku: str


class AgentResponse(BaseModel):
    """回答，以及可选的售后草稿。"""

    answer: str
    draft: TicketDraft | None = None  # 普通回答没有草稿


AgentRunStatus = Literal["pending", "running", "waiting", "completed", "failed", "cancelled", "expired"]


class AgentRunCreate(BaseModel):
    """创建执行；身份和会话编号由已鉴权接口提供。"""

    model_config = ConfigDict(extra="forbid")

    request_id: UUID  # 同一请求重试时使用同一个编号。


class AgentRunRead(BaseModel):
    """前端查看的执行状态，不返回图内部检查点。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    conversation_id: UUID
    request_id: UUID
    status: AgentRunStatus
    graph_version: int

    ticket_draft_id: UUID | None
    draft_version: int | None
    error_code: str | None
    expires_at: datetime | None

    created_at: datetime
    updated_at: datetime


class AgentRunResume(BaseModel):
    """提交审批决定，不允许替换已经保存的草稿内容。"""

    model_config = ConfigDict(extra="forbid")

    decision: Literal["confirm", "cancel"]  # confirm：确认；cancel：取消。
    draft_version: int = Field(ge=1)  # 必须对应用户看到的草稿版本。


AgentIntent = Literal["chitchat", "product", "knowledge", "ticket", "clarify"]


class AgentRoute(BaseModel):
    """模型只能选择已有业务节点。"""

    model_config = ConfigDict(extra="forbid")
    intent: AgentIntent = Field(description=get_prompt("field_agent_route_intent"))


class AgentApprovalState(BaseModel):
    """等待确认所需的固定草稿信息，不保存草稿正文。"""

    draft_id: UUID
    draft_version: int = Field(ge=1)
    decision: Literal["confirm", "cancel"] | None = None


class AgentApprovalResult(BaseModel):
    """审批后的执行状态，以及确认成功时的正式售后单。"""

    run: AgentRunRead
    ticket: TicketRead | None = None
