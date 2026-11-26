from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# 根据当前文件定位 backend，避免启动目录变化导致找不到 .env。
BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str = "ProductDesk API"
    debug: bool = False

    # 数据库连接参数分开配置，避免密码包含 @、/ 等字符时手拼 URL 出错。
    db_host: str = "localhost"
    db_port: int = 5432
    db_name: str = "productdesk"
    db_user: str = "productdesk"

    # 必填，不提供默认密码。
    # SecretStr 在常规打印配置时隐藏明文，但实际连接时仍需取出原值。
    db_password: SecretStr

    # Redis 连接配置：连接 Windows 本机映射端口。
    redis_host: str = "127.0.0.1"
    redis_port: int = 6380

    # db 是 Redis 逻辑库编号，不是 PostgreSQL 数据库名称。
    # 本项目使用默认的 0 号库；后续通过键前缀区分业务。
    redis_db: int = 0

    # 验证码摘要的服务端密钥，至少 32 个字符，不设置默认值。
    # SecretStr 避免常规打印配置时直接暴露明文。
    auth_code_secret: SecretStr = Field(min_length=32)

    # SMTP（邮件发送协议）服务器；QQ 邮箱使用 SSL 加密端口。
    smtp_host: str = "smtp.qq.com"
    smtp_port: int = Field(default=465, ge=1, le=65535)

    # 完整发件邮箱，以及邮箱服务生成的授权码（不是 QQ 密码）。
    smtp_user: str
    smtp_password: SecretStr = Field(min_length=1)

    # 邮件连接及操作的超时时间，单位为秒。
    smtp_timeout_seconds: int = Field(default=10, ge=1, le=60)
    session_ttl_seconds: int = Field(ge=1)
    prelogin_ttl_seconds: int = Field(ge=1)

    # 累计多少次密码失败后，要求人机验证。
    password_failure_limit: int = Field(ge=1)

    # 失败计数窗口，单位秒。
    password_failure_ttl_seconds: int = Field(ge=1)

    # 自建滑块挑战、一次性放行票据及签发限流，时间单位分别为秒/毫秒。
    human_challenge_ttl_seconds: int = Field(default=120, ge=30, le=600)
    human_ticket_ttl_seconds: int = Field(default=60, ge=10, le=300)
    human_max_attempts: int = Field(default=3, ge=1, le=5)
    human_challenge_rate_limit: int = Field(default=5, ge=1, le=20)
    human_min_duration_ms: int = Field(default=180, ge=100, le=2000)
    human_tolerance_px: int = Field(default=3, ge=1, le=5)
    # 可信网页来源，至少配置一个。
    # CORS 和接口来源检查共用，不在各处重复写地址。
    trusted_origins: list[str] = Field(min_length=1)

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_prefix="PRODUCTDESK_",
        # 未声明的配置直接报错，便于发现配置拼写错误。
        extra="forbid",
        # 校验失败时隐藏输入值，避免授权码等配置出现在错误日志中。
        hide_input_in_errors=True,
    )


@lru_cache()
def get_settings() -> Settings:
    # 缓存配置对象，避免每次调用都重新读取和解析配置。
    # 修改环境变量或 .env 后，需要重启应用。
    return Settings()
