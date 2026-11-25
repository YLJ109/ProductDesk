from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

class Product(Base):
    # Python 类名为 Product，数据库中的表名为 products。
    __tablename__ = "products"

    # 数据库约束，即使绕过 API 直接写数据库，也必须满足。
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

    # UUID 类型由 SQLAlchemy 根据注解推导。
    # 传入 uuid4 函数，每次插入时再调用，生成不同的 ID。
    id:Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4,
    )

    # 当前单空间阶段，产品编号全表唯一。
    # 后续改为 workspace_id + sku 联合唯一。
    sku:Mapped[str] = mapped_column(
        String(length=64),
        unique=True,
        nullable=False,
    )

    name:Mapped[str] = mapped_column(
        String(length=200),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    status:Mapped[str] = mapped_column(
        String(length=20),
        nullable=False,
        server_default="active",
    )

    # 先保存版本号；后续更新逻辑还需要显式校验和递增，
    # 单独存在这个字段并不会自动防止并发覆盖。
    version:Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
    )

    created_at:Mapped[datetime] = mapped_column(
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