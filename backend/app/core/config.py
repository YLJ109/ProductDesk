from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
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
    session_cookie_name: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    prelogin_cookie_name: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_-]+$")
    cookie_path: str = Field(pattern=r"^/[^;\s]*$")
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
    auth_code_ttl_seconds: int = Field(default=300, ge=1)
    auth_code_cooldown_seconds: int = Field(default=60, ge=1)
    auth_code_max_attempts: int = Field(default=5, ge=1)
    password_setup_ttl_seconds: int = Field(default=300, ge=1)
    human_rate_window_seconds: int = Field(default=60, ge=1)

    session_ttl_seconds: int = Field(ge=1)  # 登录有效期，秒
    prelogin_ttl_seconds: int = Field(ge=1)  # 预登录有效期，秒

    password_failure_limit: int = Field(ge=1)

    password_failure_ttl_seconds: int = Field(ge=1)

    human_challenge_ttl_seconds: int = Field(default=120, ge=30, le=600)
    human_ticket_ttl_seconds: int = Field(default=60, ge=10, le=300)
    human_max_attempts: int = Field(default=3, ge=1, le=5)
    human_challenge_rate_limit: int = Field(default=5, ge=1, le=20)
    human_min_duration_ms: int = Field(default=180, ge=100, le=2000)
    human_tolerance_px: int = Field(default=3, ge=1, le=5)

    trusted_origins: list[str] = Field(min_length=1)

    invitation_ttl_seconds: int = Field(ge=1)  # 邀请有效期，单位秒，必须大于零

    storage_root: Path  # 上传文件的根目录，Path 表示文件系统路径
    max_upload_bytes: int = Field(ge=1)  # 单个文件最大字节数，必须大于零
    max_pdf_pages: int = Field(ge=1)  # 单个 PDF 最大页数，解析前检查

    celery_broker_url: SecretStr  # 任务队列的 Redis 地址，可能包含密码
    celery_queue_name: str = Field(min_length=1)  # 当前项目使用的队列名称

    @field_validator("storage_root")
    @classmethod
    def resolve_storage_root(cls, value: Path) -> Path:
        return resolve_project_path(value)  # 配置加载时转换为完整路径

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_prefix="PRODUCTDESK_",
        extra="forbid",
        hide_input_in_errors=True,
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()
