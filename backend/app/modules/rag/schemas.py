from pydantic import BaseModel, ConfigDict, Field


class ParsedBlock(BaseModel):
    """解析得到的文本块，尚未按检索长度切分。"""

    model_config = ConfigDict(extra="forbid")  # 拒绝未声明的字段

    text: str = Field(min_length=1)  # 文本正文，不能为空
    page_number: int | None = Field(default=None, ge=1)  # 原文页码，从 1 开始；未知时为空


class ParsedDocument(BaseModel):
    """整份文档的解析结果，供预览和切分使用。"""

    model_config = ConfigDict(extra="forbid")  # 拒绝未声明的字段

    parser_version: str = Field(min_length=1, max_length=100)  # 解析器及项目适配版本
    blocks: list[ParsedBlock] = Field(min_length=1)  # 按原文顺序排列，至少包含一块
