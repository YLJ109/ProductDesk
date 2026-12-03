from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Message(Base):
    """保存用户问题、助手回答及其生成状态。"""

    __tablename__ = "conversation_messages"

    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_conversation_messages_role"),
        CheckConstraint(
            "status IN ('generating', 'completed', 'stopped', 'failed')", name="ck_conversation_messages_status"
        ),
        CheckConstraint("position >= 1", name="ck_conversation_messages_position"),
        # 同一段对话内，每条消息的顺序编号不能重复。
        UniqueConstraint("conversation_id", "position", name="uq_conversation_messages_position"),
        # 同次发送最多保存一条用户消息和一条助手消息。
        UniqueConstraint("conversation_id", "request_id", "role", name="uq_conversation_messages_request_role"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # 删除对话时可连同消息删除；删除接口仍须检查用户权限。
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))

    request_id: Mapped[UUID] = mapped_column()  # 一次发送的编号，问题和回答共用
    position: Mapped[int] = mapped_column()  # 对话内顺序：1、2、3……
    role: Mapped[str] = mapped_column(String(20))  # user：用户；assistant：助手

    # 存 Markdown 原文，不存前端渲染后的 HTML。
    content: Mapped[str] = mapped_column(Text, server_default="")

    # 用户消息通常直接完成；助手消息先 generating，再更新到最终状态。
    status: Mapped[str] = mapped_column(String(20), server_default="completed")

    # 保存引用编号及片段 ID；读取历史时重新检查资料是否仍可访问。
    sources: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")

    # 兼容已有迁移的历史选中文档快照；当前读取仍以实时授权范围为准。
    document_ids: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)

    # 保存最终执行摘要；旧消息为空，不伪造历史耗时。
    execution_trace: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")

    # 只关联草稿编号，重新打开时读取草稿最新状态。
    ticket_draft_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("ticket_drafts.id", ondelete="RESTRICT"), index=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
