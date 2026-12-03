from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.knowledge.schemas.document import DocumentRead
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseRead
from app.modules.tickets.schemas import TicketDetail


class ProductCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    sku: str = Field(min_length=1, max_length=64, description="产品编号")

    name: str = Field(min_length=1, max_length=200, description="产品名称")

    description: str | None = Field(default=None, max_length=5000, description="产品描述")


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sku: str
    name: str
    description: str | None

    status: Literal["active", "archived"]

    version: int = Field(ge=1)

    created_at: datetime
    updated_at: datetime


class ProductListResponse(BaseModel):
    items: list[ProductRead]

    total: int = Field(ge=0)

    page: int = Field(ge=1)

    page_size: int = Field(ge=1, le=100)


class ProductUpdate(ProductCreate):
    description: str | None = Field(max_length=5000, description="产品描述:传null表示清空")

    version: int = Field(ge=1, description="上次读取产品时获取的版本号")


class ProductArchive(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1, description="上次读取产品时获取的版本号")


class ProductSupportInfo(BaseModel):
    """当前权限内的关联资料与工单窗口。"""

    bases: list[KnowledgeBaseRead]
    documents: list[DocumentRead]
    document_total: int
    tickets: list[TicketDetail]
    ticket_total: int
    page: int
    page_size: int
