from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field,ConfigDict

class ProductCreate(BaseModel):
    # Create（创建）：只声明新增产品允许提交的字段。
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True
    )

    sku: str = Field(
        min_length=1,
        max_length=64,
        description="产品编号",
    )

    name:str = Field(
        min_length=1,
        max_length=200,
        description="产品名称"
    )

    description: str | None = Field(
        default=None,
        max_length=5000,
        description="产品描述",
    )

class ProductRead(BaseModel):
    # Read(读取):声明接口返回的数据
    # 允许 ORM 对象属性读取字段,而不是接受字典
    model_config = ConfigDict(from_attributes=True)

    id:UUID
    sku:str
    name:str
    description:str | None


    # 固定状态
    status:Literal["active","archived"]

    version: int = Field(ge=1)

    created_at:datetime
    updated_at:datetime

class ProductListResponse(BaseModel):
    # List(列表):声明接口返回的数据
    items:list[ProductRead]

    # 总数
    total:int = Field(ge=0)

    # 分页
    page:int = Field(ge=1)

    # 每页数量
    page_size:int = Field(ge=1,le=100)

class ProductUpdate(ProductCreate):
    description:str | None = Field(
        max_length=5000,
        description="产品描述:传null表示清空"
    )

    version:int = Field(
        ge=1,
        description="上次读取产品时获取的版本号"
    )


class ProductArchive(BaseModel):
    # Archive（归档）：保留记录，改变使用状态。
    # forbid（禁止）：拒绝客户端夹带 status 等额外字段。
    model_config = ConfigDict(extra="forbid")

    # 请求方上次读取的版本号，必须为正整数。
    version: int = Field(
        ge=1,
        description="上次读取产品时获取的版本号",
    )