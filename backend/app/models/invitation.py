from datetime import datetime  # 日期时间
from uuid import UUID, uuid4  # UUID 编号与随机编号生成函数

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base  # 所有数据库模型共用的基类


class Invitation(Base):
    __tablename__ = "invitations"

    __table_args__ = (
        CheckConstraint(
            "role IN ('admin', 'member')",
            name="ck_invitations_role",
        ),  # 这个逗号不能省略
    )

    id:Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    workspace_id:Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id",ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    email:Mapped[str] = mapped_column(String(255), nullable=False)

    role:Mapped[str] = mapped_column(String(10), nullable=False)

    token_digest:Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        unique=True
    )

    invited_by:Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False
    )

    expires_at:Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # 未接受邀请时为空

    created_at:Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
