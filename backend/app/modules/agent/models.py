from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AgentRun(Base):
    """一次可恢复的助手执行，图内部状态由检查点保存。"""

    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'running', 'waiting', 'completed', 'failed', 'cancelled', 'expired')",
            name="ck_agent_runs_status",
        ),
        CheckConstraint("graph_version >= 1", name="ck_agent_runs_graph_version"),
        CheckConstraint("draft_version IS NULL OR draft_version >= 1", name="ck_agent_runs_draft_version"),
        CheckConstraint(
            "status != 'waiting' OR (ticket_draft_id IS NOT NULL AND draft_version IS NOT NULL)",
            name="ck_agent_runs_waiting_draft",
        ),
        UniqueConstraint("conversation_id", "request_id", name="uq_agent_runs_request"),
        Index(
            "uq_agent_runs_active_conversation",
            "conversation_id",
            unique=True,
            postgresql_where=text("status IN ('pending', 'running', 'waiting')"),
        ),
        Index("ix_agent_runs_owner_created", "created_by", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id", ondelete="RESTRICT"))
    request_id: Mapped[UUID] = mapped_column()  # 同一次发送重试时保持不变。

    # 身份与范围由服务端从已鉴权的会话读取。
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="RESTRICT"))
    knowledge_base_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="RESTRICT"))
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))

    status: Mapped[str] = mapped_column(String(20), server_default="pending")
    graph_version: Mapped[int] = mapped_column(server_default="1")  # 工作流结构版本。

    ticket_draft_id: Mapped[UUID | None] = mapped_column(ForeignKey("ticket_drafts.id", ondelete="RESTRICT"))
    draft_version: Mapped[int | None] = mapped_column()  # 进入等待时固定待确认版本。
    error_code: Mapped[str | None] = mapped_column(String(64))  # 只保存安全错误码。

    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
