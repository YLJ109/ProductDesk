from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Conversation(Base):
    """一段对话，固定使用一个空间和知识库。"""

    __tablename__ = "conversations"

    __table_args__ = (
        CheckConstraint("mode IN ('knowledge', 'agent')", name="ck_conversations_mode"),
        # 左侧列表按当前用户、模式和最近更新时间查询。
        Index("ix_conversations_owner_mode_updated", "created_by", "mode", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # 对话默认仅创建者可见；空间成员身份不能替代对话所有权检查。
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))

    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="RESTRICT"), index=True)
    knowledge_base_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="RESTRICT"), index=True)

    product_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"), nullable=True
    )  # 会话范围创建后固定。

    mode: Mapped[str] = mapped_column(String(20))  # knowledge：知识库问答；agent：智能助手
    title: Mapped[str] = mapped_column(String(100), server_default="新对话")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 逻辑删除时间。
