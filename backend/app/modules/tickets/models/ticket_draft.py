from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TicketDraft(Base):
    """保存待用户确认的售后草稿。"""

    __tablename__ = "ticket_drafts"

    # 数据库也限制状态和版本，避免绕过接口写入错误数据。
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'confirmed', 'cancelled')", name="ck_ticket_drafts_status"),
        CheckConstraint("version >= 1", name="ck_ticket_drafts_version"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)  # 草稿编号

    # 确认时必须同时检查空间和创建人，不能只凭草稿编号操作。
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="RESTRICT"), index=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)

    # 保留草稿使用的知识库和产品，确认时重新检查访问权限与归属。
    knowledge_base_id: Mapped[UUID] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="RESTRICT"), index=True)
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="RESTRICT"), index=True)

    subject: Mapped[str] = mapped_column(String(100))  # 问题标题
    description: Mapped[str] = mapped_column(Text)  # 问题详情

    # JSONB 保存依据编号数组；UUID 转成字符串后写入。
    evidence_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")

    # 版本用于确认用户看到的草稿没有被修改。
    version: Mapped[int] = mapped_column(server_default="1")

    # pending：待确认；confirmed：已确认；cancelled：已取消。
    status: Mapped[str] = mapped_column(String(20), server_default="pending")

    # 由业务层指定过期时间；确认时检查，过期后拒绝创建售后单。
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
