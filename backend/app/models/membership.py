from datetime import datetime  # 日期时间类型
from uuid import UUID  # UUID 编号类型

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Membership(Base):
    __tablename__ = "memberships"  # 数据库表名：空间成员关系

    __table_args__ = (
        CheckConstraint(
            "role IN ('owner', 'admin', 'member')",
            name="ck_memberships_role",  # 角色只能是所有者、管理员或普通成员
        ),
        CheckConstraint(
            "status IN ('active', 'removed')",
            name="ck_memberships_status",  # 成员状态只能是有效或已移除
        ),
    )

    # 空间编号：表示这条成员关系属于哪个空间。
    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        primary_key=True,  # 联合主键的第一部分
    )

    # 用户编号：表示加入空间的是哪个用户。
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        primary_key=True,  # 联合主键的第二部分
        index=True,  # 方便查询某个用户加入的全部空间
    )

    # 成员角色：owner 所有者；admin 管理员；member 普通成员。
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="member",  # 默认普通成员，不自动授予管理权限
    )

    # 成员状态：active 有效；removed 已被移除。
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="active",
    )

    # 成员关系创建时间：首次加入空间时生成。
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )