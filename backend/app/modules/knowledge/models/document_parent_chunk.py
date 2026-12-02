"""保存父片段，供检索后取回完整上下文。"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DocumentParentChunk(Base):
    """文档版本中的一个章节或大段正文。"""

    __tablename__ = "document_parent_chunks"

    __table_args__ = (
        UniqueConstraint("version_id", "parent_index", name="uq_parent_chunks_version_index"),
        CheckConstraint("parent_index >= 0", name="ck_parent_chunks_index"),
        CheckConstraint("length(trim(content)) > 0", name="ck_parent_chunks_content"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)  # 父片段编号
    version_id: Mapped[UUID] = mapped_column(ForeignKey("document_versions.id", ondelete="RESTRICT"))
    parent_index: Mapped[int] = mapped_column()  # 版本内的顺序，从 0 开始
    title: Mapped[str] = mapped_column(Text, default="")  # 没有标题时为空字符串
    content: Mapped[str] = mapped_column(Text)  # 完整父片段正文
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
