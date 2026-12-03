"""平台管理输入输出契约，显式限制可见字段。"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class PlatformOverviewResponse(BaseModel):
    """只返回账号数量，不暴露邮箱、凭据或租户正文。"""

    users_total: int
    users_active: int
    users_disabled: int


class PlatformUserResponse(BaseModel):
    """只返回管理所需字段，不返回密码哈希。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    status: Literal["active", "disabled"]
    is_platform_admin: bool
    session_version: int


class PlatformUserListResponse(BaseModel):
    """分页返回账号，避免一次加载全部用户。"""

    items: list[PlatformUserResponse]
    total: int


class UserStatusRequest(BaseModel):
    """禁止客户端夹带身份或提权字段。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["active", "disabled"]
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=500)


class PlatformWorkspaceResponse(BaseModel):
    """仅返回空间管理所需的基本信息。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    owner_id: UUID
    status: str
    created_at: datetime


class PlatformWorkspaceListResponse(BaseModel):
    """空间分页结果。"""

    items: list[PlatformWorkspaceResponse]
    total: int


class PlatformTaskResponse(BaseModel):
    """任务运行信息，不包含正文、检查点或错误详情。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    status: str
    created_at: datetime
    updated_at: datetime


class PlatformTaskListResponse(BaseModel):
    """不同任务类别分别分页。"""

    kind: Literal["document", "agent"]
    items: list[PlatformTaskResponse]
    total: int


class PlatformAuditResponse(BaseModel):
    """审计列表只公开必要信息，不透传任意变更数据。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID | None
    target_user_id: UUID
    action: str
    reason: str
    created_at: datetime


class PlatformAuditListResponse(BaseModel):
    """审计分页结果。"""

    items: list[PlatformAuditResponse]
    total: int


class ModelConnection(BaseModel):
    """OpenAI 兼容连接的非敏感设置；未启用的连接可暂不填写。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    base_url: str = Field(default="", max_length=500)
    model: str = Field(default="", max_length=200)
    timeout_seconds: int = Field(default=60, ge=5, le=600)
    max_tokens: int = Field(default=2048, ge=8, le=32768)
    stream_usage: bool = False


class ModelConnectionWrite(ModelConnection):
    """密钥留空保持原值，清除须显式指定，不接收加密文本。"""

    api_key: SecretStr | None = Field(default=None, max_length=4096)
    clear_api_key: bool = False


class ModelConnectionRead(ModelConnection):
    """浏览器只知道密钥是否存在。"""

    has_api_key: bool


class ModelConfigurationWrite(BaseModel):
    """完整配置与乐观锁版本。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    expected_version: int = Field(ge=0)
    active_provider: Literal["bailian", "ollama"]
    cloud: ModelConnectionWrite
    local: ModelConnectionWrite
    reason: str = Field(min_length=1, max_length=500)


class ModelConfigurationRead(BaseModel):
    """平台模型配置，绝不公开明文或密文密钥。"""

    version: int
    active_provider: Literal["bailian", "ollama"]
    cloud: ModelConnectionRead
    local: ModelConnectionRead
    allowed_hosts: list[str]
    source: Literal["environment", "database"]


class ModelConnectionTest(BaseModel):
    """只测试未保存的连接，不产生配置变更。"""

    model_config = ConfigDict(extra="forbid")
    provider: Literal["bailian", "ollama"]
    connection: ModelConnectionWrite


class ModelConnectionResult(BaseModel):
    """固定连接探针结果，不返回供应商敏感错误。"""

    ok: bool
    duration_ms: int = Field(ge=0)
    message: str
