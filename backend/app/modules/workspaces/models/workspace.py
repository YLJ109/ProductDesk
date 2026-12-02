from datetime import datetime  # 日期时间类型
from uuid import UUID, uuid4  # UUID 类型；uuid4 用于生成随机唯一编号

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Workspace(Base):
    __tablename__ = "workspaces"  # 数据库表名：工作空间

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'archived')",  # 状态只能是启用或归档
            name="ck_workspaces_status",  # 数据库约束名称，方便定位错误
        ),
    )

    # 空间编号：主键；新增记录时自动生成 UUID。
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    # 空间名称：最长 100 个字符，不允许为 NULL。
    name: Mapped[str] = mapped_column(String(100), nullable=False)

    # 所有者编号：指向 users 表中某个用户的 id。
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),  # 仍拥有空间的用户不能直接删除
        nullable=False,  # 每个空间必须有所有者
        index=True,  # 建立索引，方便按所有者查询空间
    )

    # 空间状态：active 表示启用；archived 表示归档。
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="active",  # 插入时未提供状态，由数据库填入 active
    )

    # 创建时间：保存时区信息，插入记录时由数据库生成。
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    # 更新时间：初始为创建时间，SQLAlchemy 更新记录时自动更新。
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # 逻辑删除时间。
