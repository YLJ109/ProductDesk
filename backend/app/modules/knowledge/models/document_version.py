from datetime import datetime  # 时间类型
from uuid import UUID, uuid4  # 编号类型、随机编号

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DocumentVersion(Base):
    """文档的一次处理版本，重新处理时创建新记录。"""

    __tablename__ = "document_versions"

    __table_args__ = (
        CheckConstraint(
            "status IN ('uploaded', 'parsing', 'chunking', 'embedding', 'ready', 'published', 'failed')",
            name="ck_document_versions_status",
        ),  # 限定允许保存的处理状态
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)  # 版本编号

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="RESTRICT"), nullable=False, index=True
    )  # 这个版本属于哪一份文档

    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="uploaded"
    )  # 初始状态：原文件已保存，尚未解析

    object_key: Mapped[str] = mapped_column(
        String(500), nullable=False
    )  # 原文件的存储标识，由后端生成，不接收客户端指定的存储路径

    parsed_object_key: Mapped[str | None] = mapped_column(String(500), nullable=True)  # 解析结果

    chunked_object_key: Mapped[str | None] = mapped_column(String(500), nullable=True)  # 切分结果文件的存储标识
    chunking_profile: Mapped[str | None] = mapped_column(String(200), nullable=True)  # 生成该结果时实际使用的切分规则

    parser_version: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )  # 解析器名称和版本；尚未选择解析器时为空

    embedding_profile: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )  # 向量化配置标识；P5 使用，尚未选择配置时为空

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )  # 版本创建时间

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )  # 版本记录最后更新时间
