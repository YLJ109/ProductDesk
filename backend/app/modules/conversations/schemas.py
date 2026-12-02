from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import get_settings
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseAnswerSource

# 重复使用的类型放在顶部，避免多处定义。
ConversationMode = Literal["knowledge", "agent"]
MessageRole = Literal["user", "assistant"]
MessageStatus = Literal["generating", "completed", "stopped", "failed"]


class ConversationCreate(BaseModel):
    """新建对话的输入；空间和知识库编号由接口路径提供。"""

    # 拒绝额外字段，自动清理字符串两侧空白。
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: UUID | None = None
    mode: ConversationMode
    title: str = Field(default="新对话", min_length=1, max_length=100)


class ConversationRead(BaseModel):
    """左侧历史列表使用的对话信息。"""

    # 允许直接从 SQLAlchemy 模型读取字段。
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    knowledge_base_id: UUID
    product_id: UUID | None = None
    mode: ConversationMode
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationPage(BaseModel):
    """对话列表的分页结果。"""

    items: list[ConversationRead]
    total: int
    page: int
    page_size: int


class ConversationDraftRead(BaseModel):
    """历史消息关联的草稿，读取数据库中的当前状态。"""

    id: UUID
    product_id: UUID
    product_name: str
    product_sku: str
    subject: str
    description: str
    version: int
    status: Literal["pending", "confirmed", "cancelled"]
    expires_at: datetime
    ticket_id: UUID | None = None  # 确认后的正式售后单编号。


class ExecutionStep(BaseModel):
    """已结束的真实执行步骤，不保存模型思考或工具参数。"""

    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(ge=1, strict=True)
    kind: Literal["routing", "model", "tool", "rewrite", "retrieval", "validation"]
    status: Literal["completed", "failed", "stopped"]
    duration_ms: int = Field(ge=0, strict=True)


class ExecutionTrace(BaseModel):
    """消息执行摘要；旧消息没有可追溯的耗时。"""

    model_config = ConfigDict(extra="forbid")

    steps: list[ExecutionStep] = Field(default_factory=list, max_length=100)
    total_duration_ms: int | None = Field(default=None, ge=0, strict=True)

    @model_validator(mode="after")
    def validate_steps(self):
        """步骤按实际开始顺序编号，禁止重复或缺号。"""
        if [step.sequence for step in self.steps] != list(range(1, len(self.steps) + 1)):
            raise ValueError("执行步骤编号必须从 1 开始连续递增")
        if self.steps and self.total_duration_ms is None:
            raise ValueError("有执行步骤时必须提供总耗时")
        return self


class MessageRead(BaseModel):
    """历史消息；正文保留 Markdown 原文。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    request_id: UUID  # 同一次发送的问题与回答共用这个编号
    position: int  # 消息在对话中的顺序
    role: MessageRole
    content: str
    status: MessageStatus
    execution_trace: ExecutionTrace = Field(default_factory=ExecutionTrace)
    references: list[KnowledgeBaseAnswerSource] = Field(default_factory=list)
    unavailable_sources: int = 0
    draft: ConversationDraftRead | None = None
    created_at: datetime
    updated_at: datetime


class MessagePage(BaseModel):
    """按消息顺序分批读取历史记录。"""

    items: list[MessageRead]
    has_more: bool  # 是否还有后续消息


class MessageCreate(BaseModel):
    """发送一次问题；网络重试时使用同一个 request_id。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    request_id: UUID
    content: str = Field(min_length=1, max_length=get_settings().chat_input_max_chars)


class TurnRead(BaseModel):
    """一次问答的两条消息，以及是否本次新建。"""

    created: bool
    product_id: UUID | None = None
    mode: ConversationMode
    user_message: MessageRead
    assistant_message: MessageRead


class SourceReference(BaseModel):
    """数据库只保存引用定位信息，不重复保存文档正文。"""

    id: UUID
    version_id: UUID
    number: int = Field(ge=1)
    content_length: int = Field(ge=0, le=100000)


class ConversationRename(BaseModel):
    """只允许修改展示标题。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=100)


class ModelUsageGroup(BaseModel):
    """按供应商/模型汇总，明确已知 token 的覆盖范围。"""

    provider: str
    model: str
    calls: int
    failed_calls: int
    stopped_calls: int
    known_usage_calls: int
    reported_total_tokens: int | None
    total_duration_ms: int


class WorkspaceUsageRead(BaseModel):
    """空间指定保存时间窗口内的用量，不公开对话内容。"""

    workspace_id: UUID
    start_at: datetime
    end_at: datetime
    groups: list[ModelUsageGroup]
