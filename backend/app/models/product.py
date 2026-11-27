from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, func

class Product(Base):
    __tablename__ = "products"

    __table_args__ = (
        CheckConstraint("status IN ('active', 'archived')",name="ck_products_status",),
        CheckConstraint("version >= 1",name="ck_products_version",),
        UniqueConstraint("workspace_id", "sku", name="uq_products_workspace_sku"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True,default=uuid4,)

    sku: Mapped[str] = mapped_column(String(64), nullable=False)

    name: Mapped[str] = mapped_column(
        String(length=200),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    status: Mapped[str] = mapped_column(
        String(length=20),
        nullable=False,
        server_default="active",
    )

    # 更新语句同时检查版本号，防止覆盖并发修改。
    version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
    )

    # 产品所属空间；迁移期间允许为空，待旧产品明确归属后改为必填。
    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", name="fk_products_workspace_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
