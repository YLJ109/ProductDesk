from datetime import datetime  # 创建时间、更新时间的类型
from typing import Literal  # 限定字段只能使用指定的值
from uuid import UUID  # 知识库编号、空间编号的类型

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings

# 可见范围：空间成员可见，或者仅管理员可见。
KnowledgeBaseVisibility = Literal["workspace", "managers"]


class KnowledgeBaseCreate(BaseModel):
    """创建知识库时允许提交的数据。"""

    model_config = ConfigDict(
        extra="forbid",  # 拒绝未声明的字段，例如偷偷传入 workspace_id
        str_strip_whitespace=True,  # 去掉名称首尾空白
    )

    name: str = Field(
        min_length=1,  # 去掉空白后，名称至少有一个字符
        max_length=100,  # 与数据库字段长度保持一致
    )

    visibility: KnowledgeBaseVisibility = "managers"  # 默认仅管理员可见


class KnowledgeBaseRead(BaseModel):
    """查询或创建成功后返回的知识库信息。"""

    model_config = ConfigDict(
        from_attributes=True  # 允许从数据库模型对象读取字段
    )

    id: UUID  # 知识库编号
    workspace_id: UUID  # 所属工作空间编号
    name: str  # 知识库名称
    visibility: KnowledgeBaseVisibility  # 可见范围
    created_at: datetime  # 创建时间
    updated_at: datetime  # 更新时间


class KnowledgeBaseSearchRequest(BaseModel):
    """知识库检索参数。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: UUID | None = None  # 指定产品时包含该产品和通用资料。
    query: str = Field(min_length=1, max_length=get_settings().chat_input_max_chars)  # 用户的问题
    top_k: int = Field(default=5, ge=1, le=100)  # 召回的子片段数量


class KnowledgeBaseSearchHit(BaseModel):
    """检索后返回的完整父片段。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID  # 父片段编号
    version_id: UUID  # 文档版本编号
    title: str  # 章节标题
    content: str  # 完整父正文


class KnowledgeBaseAnswerSource(KnowledgeBaseSearchHit):
    """实际提供给模型的参考资料。"""

    number: int  # 对应回答中的 [1]、[2]


class KnowledgeBaseAnswerResponse(BaseModel):
    """回答及参考资料列表。"""

    answer: str
    sources: list[KnowledgeBaseAnswerSource]


class SourceSection(BaseModel):
    """已授权的原文定位段落。"""

    id: UUID
    title: str
    content: str


class SourceContext(BaseModel):
    """当前生效资料的来源窗口。"""

    document_id: UUID
    filename: str
    version_id: UUID
    parent_id: UUID
    sections: list[SourceSection]
