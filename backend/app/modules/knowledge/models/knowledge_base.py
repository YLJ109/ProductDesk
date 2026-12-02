from datetime import datetime  # 日期时间类型
from uuid import UUID, uuid4  # UUID 编号类型、随机编号生成函数

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class KnowledgeBase(Base):
    """工作空间内的知识库，用于组织文档。"""

    __tablename__ = "knowledge_bases"  # 数据库表名

    __table_args__ = (
        CheckConstraint(
            "visibility IN ('workspace', 'managers')", name="ck_knowledge_bases_visibility"
        ),  # 数据库只允许这两种可见范围
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)  # 知识库编号

    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,  # 每个知识库必须属于一个工作空间
        index=True,  # 建立索引，方便按工作空间查询知识库
    )

    name: Mapped[str] = mapped_column(
        String(100),  # 名称最长 100 个字符
        nullable=False,
    )

    visibility: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="managers",  # 默认仅管理员可见，按需开放给空间成员
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),  # 保存带时区的时间
        nullable=False,
        server_default=func.now(),  # 插入时由数据库生成创建时间
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),  # SQLAlchemy 执行更新时设置更新时间
    )

    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 逻辑删除时间。
