"""模型调用记录，只保存用量和状态，不保存对话正文。"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ModelCallRecord(Base):
    """一条记录对应一条助手消息中的一次模型调用。"""

    __tablename__ = "model_call_usage"

    __table_args__ = (
        UniqueConstraint("message_id", "run_id", name="uq_model_call_usage_message_run"),
        CheckConstraint("status IN ('completed', 'failed', 'stopped')", name="ck_model_call_usage_status"),
        CheckConstraint("duration_ms >= 0", name="ck_model_call_usage_duration"),
        CheckConstraint("input_tokens IS NULL OR input_tokens >= 0", name="ck_model_call_usage_input"),
        CheckConstraint("output_tokens IS NULL OR output_tokens >= 0", name="ck_model_call_usage_output"),
        CheckConstraint("total_tokens IS NULL OR total_tokens >= 0", name="ck_model_call_usage_total"),
        Index("ix_model_call_usage_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    message_id: Mapped[UUID] = mapped_column(ForeignKey("conversation_messages.id", ondelete="RESTRICT"))
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="RESTRICT"))
    run_id: Mapped[UUID] = mapped_column()

    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))
    duration_ms: Mapped[int] = mapped_column(BigInteger)

    # NULL 表示供应商没有返回，不用默认零掩盖未知用量。
    input_tokens: Mapped[int | None] = mapped_column(BigInteger)
    output_tokens: Mapped[int | None] = mapped_column(BigInteger)
    total_tokens: Mapped[int | None] = mapped_column(BigInteger)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
