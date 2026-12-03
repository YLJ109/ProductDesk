from functools import lru_cache
from pathlib import Path
from typing import ClassVar, Literal, Self

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict

from app.common.utils.paths import resolve_project_path

BACKEND_DIR = Path(__file__).resolve().parents[2]  # backend 目录，移动模块后仍读取同一份 .env


class Settings(BaseSettings):
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"  # 日志级别
    log_to_file: bool = False  # 默认仅控制台输出
    log_directory: Path = Path("backend/logs")  # 相对项目根目录
    log_max_bytes: int = Field(default=10485760, ge=1024)  # 单个日志文件大小上限
    log_backup_count: int = Field(default=5, ge=1, le=100)  # 每个进程保留的轮转文件数量

    app_name: str = "ProductDesk API"
    debug: bool = False
    session_cookie_name: str = Field(default="productdesk_session", min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    prelogin_cookie_name: str = Field(default="productdesk_prelogin", min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    cookie_path: str = Field(default="/api/v1", pattern=r"^/[^;\s]*$")
    cookie_secure: bool = False  # HTTPS 部署时开启

    frontend_base_url: AnyHttpUrl  # 前端网站地址，用于生成邀请链接

    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "productdesk"
    db_user: str = "productdesk"

    db_password: SecretStr

    redis_host: str = "127.0.0.1"
    redis_port: int = 6380

    redis_db: int = 0

    auth_code_secret: SecretStr = Field(min_length=32)

    smtp_host: str = "smtp.qq.com"
    smtp_port: int = Field(default=465, ge=1, le=65535)

    smtp_user: str
    smtp_password: SecretStr = Field(min_length=1)

    smtp_timeout_seconds: int = Field(default=10, ge=1, le=60)
    auth_ip_rate_limit: int = Field(default=120, ge=1)  # 同一来源在窗口内的认证写请求上限
    auth_ip_rate_window_seconds: int = Field(default=60, ge=1, le=3600)
    auth_code_ttl_seconds: int = Field(default=300, ge=1)
    auth_code_cooldown_seconds: int = Field(default=60, ge=1)
    auth_code_max_attempts: int = Field(default=5, ge=1)
    password_setup_ttl_seconds: int = Field(default=300, ge=1)
    human_rate_window_seconds: int = Field(default=60, ge=1)

    session_ttl_seconds: int = Field(default=2592000, ge=1)  # 登录有效期，秒
    prelogin_ttl_seconds: int = Field(default=900, ge=1)  # 预登录有效期，秒

    password_failure_limit: int = Field(default=3, ge=1)

    password_failure_ttl_seconds: int = Field(default=900, ge=1)

    human_challenge_ttl_seconds: int = Field(default=120, ge=30, le=600)
    human_ticket_ttl_seconds: int = Field(default=60, ge=10, le=300)
    human_max_attempts: int = Field(default=3, ge=1, le=5)
    human_challenge_rate_limit: int = Field(default=5, ge=1, le=20)
    human_min_duration_ms: int = Field(default=180, ge=100, le=2000)
    human_tolerance_px: int = Field(default=3, ge=1, le=5)

    trusted_origins: list[str] = Field(min_length=1)

    invitation_ttl_seconds: int = Field(default=604800, ge=1)  # 邀请有效期，单位秒，必须大于零

    storage_root: Path = Path("backend/storage")  # 上传文件的根目录，Path 表示文件系统路径
    max_upload_bytes: int = Field(default=20971520, ge=1)  # 单个文件最大字节数，必须大于零
    max_request_body_bytes: int = Field(default=21 * 1024 * 1024, ge=1)  # 含multipart边界与字段的接收上限
    max_pdf_pages: int = Field(default=50, ge=1)  # 单个 PDF 最大页数，解析前检查

    celery_broker_url: SecretStr  # 任务队列的 Redis 地址，可能包含密码
    celery_queue_name: str = Field(default="productdesk_documents", min_length=1)  # 当前项目使用的队列名称
    parse_expiry_enabled: bool = True  # Beat 是否定时投递超时扫描任务
    parse_expiry_interval_seconds: int = Field(default=60, ge=10, le=3600)  # 扫描间隔秒数
    parse_heartbeat_timeout_seconds: int = Field(default=1800, ge=600, le=604800)  # 无心跳超时秒数
    parse_expiry_batch_size: int = Field(default=100, ge=1, le=500)  # 每次扫描最多处理条数

    parse_task_time_limit_seconds: int = Field(default=1200, ge=60, le=7200)  # prefork 子进程硬时限
    parse_worker_max_memory_kb: int = Field(default=1048576, ge=65536)  # 子进程任务结束后超额则回收
    parse_redispatch_enabled: bool = True  # 定期补投仍在排队的旧任务
    parse_redispatch_interval_seconds: int = Field(default=60, ge=10, le=3600)
    parse_redispatch_min_age_seconds: int = Field(default=300, ge=60, le=604800)
    parse_redispatch_batch_size: int = Field(default=100, ge=1, le=500)
    index_job_timeout_seconds: int = Field(default=3600, ge=600, le=604800)  # 索引最大执行时长，超时允许失败重试

    mineru_api_base: AnyHttpUrl = "https://mineru.net/api/v4"  # MinerU 接口基础地址
    mineru_api_token: SecretStr = SecretStr("")  # 接口密钥，未配置时暂不支持 PDF
    mineru_max_wait_seconds: int = Field(
        default=600, ge=30, le=3600
    )  # 轮询等待上限秒数，不含提交上传，无法中断阻塞请求
    mineru_poll_interval_seconds: int = Field(default=5, ge=1, le=60)  # 查询解析结果的间隔秒数

    max_parsed_bytes: int = Field(default=20 * 1024 * 1024, ge=1)  # 解析结果读取上限，默认 20 MiB

    chunk_size: int = Field(default=1000, ge=1, le=10000)  # 每个检索片段的字符上限，非 Token 数
    chunk_overlap: int = Field(default=150, ge=0)  # 相邻片段的目标重叠字符数，必须小于片段长度
    parent_chunk_size: int = Field(default=3000, ge=1, le=20000)  # 父片段最大字符数
    rag_fetch_multiplier: int = Field(default=1, ge=1, le=5)  # 子候选扩展倍数，保留基线，实验后配置
    rag_rrf_k: int = Field(default=60, ge=1, le=100)  # 混合排名融合参数
    model_turn_budget_units: int = Field(default=64000, ge=1024, le=1000000)  # 输入字节+输出token的保守预留单位
    model_turn_max_cost: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    model_token_prices: dict[str, tuple[float, float]] = Field(
        default_factory=dict
    )  # provider/model: 每百万输入/输出价格

    embedding_provider: Literal["bailian", "ollama"] = "bailian"  # 向量服务来源，客户端接入时使用
    embedding_api_base: AnyHttpUrl | None = None  # 百炼向量接口地址
    embedding_api_key: SecretStr = SecretStr("")  # 向量模型密钥，不写入日志
    embedding_model: str = Field(default="text-embedding-v4", min_length=1)  # 云端向量模型名称
    embedding_dimensions: int = Field(default=1024, ge=1)  # 向量维度，须与模型及 Milvus 集合一致
    embedding_batch_size: int = Field(default=10, ge=1, le=10)  # 单次请求文本条数，当前按 v4 上限设置
    embedding_timeout_seconds: int = Field(default=30, ge=1, le=300)  # 单次请求超时秒数

    llm_provider: Literal["bailian", "ollama"] = "bailian"  # 对话服务来源，与向量服务独立选择
    llm_api_base: AnyHttpUrl | None = None  # 百炼对话模型接口地址
    llm_api_key: SecretStr = SecretStr("")  # 对话模型密钥
    llm_model: str = Field(default="qwen-plus", min_length=1)  # 对话模型名称，接入时可调整
    llm_timeout_seconds: int = Field(default=60, ge=1, le=600)  # 单次请求超时秒数
    llm_stream_usage: bool = True  # 百炼请求流式尾包用量；不支持的兼容端点可关闭。
    llm_max_tokens: int = Field(default=2048, ge=1)  # 每次回答的最大生成 token 数

    ollama_api_base: AnyHttpUrl = "http://localhost:11434/v1"  # 本机 Ollama 的 OpenAI 兼容地址
    ollama_api_key: SecretStr = SecretStr("ollama")  # 本地服务无需鉴权，此值供兼容客户端占位
    ollama_model: str = ""  # 填写本机已下载的模型名称，不自动下载
    ollama_embedding_model: str = ""  # 本地向量模型名称，与对话模型分别配置
    ollama_embedding_dimensions: int = Field(default=1024, ge=1)  # 本地向量维度，须与模型实际输出一致
    ollama_stream_usage: bool = False  # 本地兼容接口未验证，默认不请求额外用量参数。
    ollama_timeout_seconds: int = Field(default=120, ge=1, le=1800)  # 本地推理请求超时秒数

    milvus_uri: AnyHttpUrl = "http://localhost:19530"  # Milvus 服务连接地址
    milvus_token: SecretStr = SecretStr("")  # 启用鉴权时填写，未启用时留空
    milvus_database: str = Field(default="default", min_length=1)  # Milvus 数据库名称
    milvus_collection_prefix: str = Field(
        default="productdesk_chunks", pattern=r"^[A-Za-z_][A-Za-z0-9_]*$"
    )  # 集合前缀，后续按向量配置区分
    milvus_timeout_seconds: int = Field(default=10, ge=1, le=120)  # 单次操作超时秒数

    rag_context_max_chars: int = Field(default=12000, ge=1, le=100000)  # 参考正文总字符上限
    rag_rewrite_enabled: bool = True  # 是否结合历史改写检索问题
    rag_rewrite_timeout_seconds: int = Field(default=10, ge=1, le=60)  # 改写最多等待秒数
    rag_rewrite_max_tokens: int = Field(default=256, ge=32, le=1024)  # 改写结果生成长度

    chat_input_max_chars: int = Field(default=2000, ge=100, le=20000)  # 用户提问字符上限，与 token 上限独立
    chat_history_max_rounds: int = Field(default=6, ge=1, le=20)  # 最多携带几轮完整问答
    chat_history_max_chars: int = Field(default=12000, ge=1, le=100000)  # 历史正文字符预算
    chat_generation_timeout_seconds: int = Field(default=3600, ge=600, le=86400)  # 单轮生成最长允许时长
    agent_model_call_limit: int = Field(default=4, ge=1, le=20)  # 一轮对话的模型调用上限
    agent_tool_call_limit: int = Field(default=6, ge=1, le=50)  # 一轮对话的工具调用上限

    agent_expiry_enabled: bool = True  # 是否启用执行过期扫描。
    agent_expiry_interval_seconds: int = Field(default=60, ge=10, le=3600)  # 扫描间隔，秒。
    agent_expiry_batch_size: int = Field(default=100, ge=1, le=500)  # 每批最多处理数量。
    agent_run_timeout_seconds: int = Field(default=900, ge=60, le=86400)  # 新执行记录的有效时长
    agent_generation_timeout_seconds: int = Field(default=180, ge=10, le=3600)  # 综合助手整轮生成时限

    model_config_encryption_key: SecretStr = SecretStr("")  # 网页模型凭据加密密钥，不入库。
    model_endpoint_allowed_hosts: list[str] = Field(
        default_factory=lambda: [
            "localhost",
            "127.0.0.1",
            "host.docker.internal",
            "dashscope.aliyuncs.com",
            "api.openai.com",
            "api.deepseek.com",
        ]
    )  # 部署允许的连接主机；已有 env 连接主机也允许。

    chat_user_concurrency: int = Field(default=2, ge=1, le=100)
    chat_workspace_concurrency: int = Field(default=8, ge=1, le=1000)
    chat_user_requests_per_minute: int = Field(default=30, ge=1)
    chat_workspace_requests_per_minute: int = Field(default=120, ge=1)
    chat_workspace_daily_turns: int = Field(default=1000, ge=1)

    model_usage_retention_days: int = Field(default=90, ge=1, le=3650)  # 用量维护窗口，天；不自动删除。
    platform_audit_retention_days: int = Field(default=365, ge=1, le=3650)  # 平台审计维护窗口，天。

    # 仅部署差异与外部连接从环境读取；业务策略随代码版本发布。
    environment_fields: ClassVar[frozenset[str]] = frozenset(
        [
            "log_level",
            "log_to_file",
            "log_directory",
            "debug",
            "cookie_secure",
            "session_ttl_seconds",
            "prelogin_ttl_seconds",
            "invitation_ttl_seconds",
            "chat_input_max_chars",
            "chat_user_concurrency",
            "chat_workspace_concurrency",
            "chat_user_requests_per_minute",
            "chat_workspace_requests_per_minute",
            "chat_workspace_daily_turns",
            "rag_fetch_multiplier",
            "rag_rrf_k",
            "model_turn_budget_units",
            "model_turn_max_cost",
            "model_token_prices",
            "frontend_base_url",
            "db_host",
            "db_port",
            "db_name",
            "db_user",
            "db_password",
            "redis_host",
            "redis_port",
            "redis_db",
            "auth_code_secret",
            "smtp_host",
            "smtp_port",
            "smtp_user",
            "smtp_password",
            "trusted_origins",
            "storage_root",
            "celery_broker_url",
            "mineru_api_base",
            "mineru_api_token",
            "embedding_provider",
            "embedding_api_base",
            "embedding_api_key",
            "embedding_model",
            "embedding_dimensions",
            "ollama_embedding_model",
            "ollama_embedding_dimensions",
            "llm_provider",
            "llm_api_base",
            "llm_api_key",
            "llm_model",
            "ollama_api_base",
            "ollama_api_key",
            "ollama_model",
            "milvus_uri",
            "milvus_token",
            "milvus_database",
            "model_config_encryption_key",
            "model_endpoint_allowed_hosts",
        ]
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ):
        """固定策略拒绝环境覆盖，显式构造仍供隔离测试注入。"""

        def deployment_only(source):
            return lambda: {
                key: value
                for key, value in source().items()
                if key in cls.environment_fields or key not in cls.model_fields
            }

        return (
            init_settings,
            deployment_only(env_settings),
            deployment_only(dotenv_settings),
            deployment_only(file_secret_settings),
        )

    @field_validator("embedding_api_base", "llm_api_base", mode="before")
    @classmethod
    def normalize_optional_model_url(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value  # 空配置表示尚未接入

    @model_validator(mode="after")
    def validate_request_limits(self) -> Self:
        """总接收上限为文件之外的表单边界与字段保留空间。"""
        if self.max_request_body_bytes < self.max_upload_bytes + 65536:
            raise ValueError("请求体上限必须至少比单文件上限多64KiB")
        return self

    @model_validator(mode="after")
    def validate_chunking(self) -> Self:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("切分重叠字符数必须小于片段长度")
        return self  # 启动时拒绝无效组合，避免任务运行后才失败

    @field_validator("storage_root")
    @classmethod
    def resolve_storage_root(cls, value: Path) -> Path:
        return resolve_project_path(value)  # 配置加载时转换为完整路径

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_prefix="",
        extra="forbid",
        hide_input_in_errors=True,
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()
