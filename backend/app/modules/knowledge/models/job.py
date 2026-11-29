from datetime import datetime  # 日期时间类型
from uuid import UUID, uuid4  # 编号类型、随机编号生成函数

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Job(Base):
    """文档后台处理任务，记录执行状态与进度。"""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')", name="ck_jobs_status"
        ),  # 限定任务状态
        CheckConstraint("progress >= 0 AND progress <= 100", name="ck_jobs_progress"),  # 进度必须为 0～100
        CheckConstraint("attempt >= 0", name="ck_jobs_attempt"),  # 执行次数不能为负数
        UniqueConstraint("document_version_id", "type", name="uq_jobs_version_type"),  # 同一版本的同类任务只能创建一次
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)  # 任务编号
    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"), nullable=False, index=True
    )  # 所属空间
    document_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="RESTRICT"), nullable=False
    )  # 要处理的文档版本
    type: Mapped[str] = mapped_column(String(40), nullable=False)  # 任务类型，例如 parse_document（解析文档）
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="queued", index=True
    )  # 排队、执行中、成功、失败
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")  # 已开始执行的次数，初始为 0
    progress: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")  # 进度百分比，范围 0～100
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)  # 错误标识，正常时为空
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )  # Worker 最近报告存活的时间
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )  # 创建时间
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )  # 更新时间
