from datetime import datetime  # 日期时间类型
from typing import Literal  # 限定允许的状态值
from uuid import UUID  # 文档、空间等编号的类型

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.schemas.job import JobRead  # 任务响应结构
from app.modules.rag.schemas import ParsedDocument  # 统一的文档解析结果

DocumentStatus = Literal[
    "uploaded",  # 原文件已保存
    "parsing",  # 正在解析正文
    "chunking",  # 正在切分文本
    "embedding",  # 正在生成向量
    "ready",  # 索引已就绪，可以发布
    "published",  # 已发布
    "failed",  # 处理失败
]


class DocumentRead(BaseModel):
    """返回给前端的文档基本信息。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID  # 文档编号
    workspace_id: UUID  # 所属工作空间编号
    knowledge_base_id: UUID  # 所属知识库编号
    product_id: UUID | None  # 关联产品编号，没有关联时为空
    display_name: str | None = None  # 自定义展示名称，原始名称保留。
    filename: str  # 原文件名，用于页面展示
    size_bytes: int  # 文件大小，单位：字节
    active_version_id: UUID | None  # 已发布的生效版本，尚未发布时为空
    created_at: datetime  # 文档创建时间
    updated_at: datetime  # 文档最后更新时间


class DocumentVersionRead(BaseModel):
    """返回给前端的版本处理信息。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID  # 版本编号
    document_id: UUID  # 所属文档编号
    status: DocumentStatus  # 当前处理状态
    created_at: datetime  # 版本创建时间
    updated_at: datetime  # 版本最后更新时间


class DocumentListResponse(BaseModel):
    """文档分页查询结果。"""

    items: list[DocumentRead]  # 当前页的文档列表
    total: int  # 符合条件的文档总数
    page: int  # 当前页码，从 1 开始
    page_size: int  # 每页最多显示多少条


class DocumentUploadResponse(BaseModel):
    """上传成功后返回文档、版本和解析任务。"""

    document: DocumentRead  # 文件基本信息
    version: DocumentVersionRead  # 本次上传创建的版本
    job: JobRead  # 本次创建的解析任务


class DocumentPreviewResponse(BaseModel):
    """文档预览信息，不包含服务器文件路径。"""

    document_id: UUID  # 文档编号
    version_id: UUID  # 本次预览的版本编号
    display_name: str | None = None  # 自定义展示名称，原始名称保留。
    filename: str  # 原文件名，用于弹窗展示
    content: ParsedDocument  # 解析器版本、文本块和原文页码


class DocumentRename(BaseModel):
    """显示名不参与文件类型判断。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=255)
