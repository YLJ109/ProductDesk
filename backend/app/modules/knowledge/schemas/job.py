from datetime import datetime  # 日期时间类型
from typing import Literal  # 限定允许的取值
from uuid import UUID  # 编号类型

from pydantic import BaseModel, ConfigDict  # 数据结构及校验配置


JobStatus = Literal["queued", "running", "succeeded", "failed"]  # 排队、执行中、成功、失败


class JobRead(BaseModel):
    """返回给前端的任务状态与进度。"""

    model_config = ConfigDict(from_attributes=True)  # 允许从数据库模型对象读取字段

    id: UUID  # 任务编号
    workspace_id: UUID  # 所属空间编号
    document_version_id: UUID  # 需要处理的文档版本编号
    type: str  # 任务类型，目前为 parse_document（解析文档）
    status: JobStatus  # 当前任务状态
    attempt: int  # 已开始执行的次数
    progress: int  # 进度百分比，范围 0～100
    error_code: str | None  # 错误标识，没有错误时为空
    created_at: datetime  # 创建时间
    updated_at: datetime  # 最后更新时间