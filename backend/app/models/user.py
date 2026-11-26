# datetime：表示账号创建、修改的时间。
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import CheckConstraint, DateTime, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base

class User(Base):
    # Python 类名为 User，数据库表名为 users。
    __tablename__ = "users"
    __table_args__ = (
        # 同一个规范化邮箱只能对应一个用户。
        UniqueConstraint("email", name="uq_users_email"),

        # active：账号正常；disabled：账号被禁用。
        CheckConstraint(
            "status IN ('active', 'disabled')",
            name="ck_users_status",
        ),
    )

    CheckConstraint(
        "session_version >= 1",
        name="ck_users_session_version",
    ),



    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    email: Mapped[str] = mapped_column(String(254), nullable=False)

    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="active",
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
    session_version: Mapped[int] = mapped_column(
        nullable=False,
        server_default="1",
    )