from datetime import datetime  # 日期时间类型
from uuid import UUID, uuid4  # 编号类型、随机编号生成函数

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Document(Base):
    """文档基本信息，文件内容由存储模块保存。"""

    __tablename__ = "documents"

    __table_args__ = (
        CheckConstraint(
            "size_bytes > 0",
            name="ck_documents_size_positive",
        ),  # 文件大小必须大于零
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)  # 文档编号

    active_version_id: Mapped[UUID | None] = mapped_column(
        ForeignKey(
            "document_versions.id",  # 指向文档版本表的编号
            name="fk_documents_active_version",  # 明确外键名称，方便迁移和回退
            ondelete="RESTRICT",  # 正在使用的版本不能被直接删除
            use_alter=True,  # 将这个外键安排为单独添加，处理两张表相互引用
        ),
        nullable=True,  # 尚未发布版本时为空
    )  # 当前正式生效的版本编号

    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )  # 所属工作空间，用于团队隔离

    knowledge_base_id: Mapped[UUID] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )  # 所属知识库，相当于文件放在哪个资料文件夹中

    product_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )  # 关联产品，可为空：通用资料不一定属于某个产品

    filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )  # 原文件名，只用于展示，不能直接拿来拼接服务器存储路径

    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )  # 文件内容的 SHA-256 摘要，用于后续判断内容是否相同

    size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )  # 文件大小，单位是字节，由后端根据实际文件计算

    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )  # 删除时间；为空表示未删除，有时间表示已逻辑删除

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )  # 上传记录的创建时间

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )  # 文档信息最后更新时间