"""平台管理审计，不保存密码、登录凭据或租户正文。"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class PlatformAuditLog(Base):
    """保留操作身份快照，不随账号删除级联消失。"""

    __tablename__ = "platform_audit_logs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    actor_id: Mapped[UUID | None] = mapped_column(nullable=True)
    target_user_id: Mapped[UUID] = mapped_column(nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    changes: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )


class ModelConfiguration(Base):
    """单行平台模型配置；密钥仅保存加密文本。"""

    __tablename__ = "platform_model_configuration"
    __table_args__ = (CheckConstraint("id = 1", name="ck_model_configuration_singleton"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[int] = mapped_column(nullable=False)
    configuration: Mapped[dict] = mapped_column(JSONB, nullable=False)
    cloud_secret: Mapped[str | None] = mapped_column(Text)
    local_secret: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[UUID] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
