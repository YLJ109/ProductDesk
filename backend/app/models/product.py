from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Product(Base):
    __tablename__ = "products"

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'archived')",
            name="ck_products_status",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_products_version",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4,
    )

    sku: Mapped[str] = mapped_column(
        String(length=64),
        unique=True,
        nullable=False,
    )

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
