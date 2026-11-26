from functools import lru_cache
from pathlib import Path
from pydantic import SecretStr

from pydantic_settings import BaseSettings, SettingsConfigDict

# 根据当前文件定位 backend，避免启动目录变化导致找不到 .env。
BACKEND_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    app_name:str = "ProductDesk API"
    debug:bool = False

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

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_prefix="PRODUCTDESK_",
        # 未声明的配置直接报错，便于发现配置拼写错误。
        extra="forbid",
    )


@lru_cache()
def get_settings() -> Settings:
    # 缓存配置对象，避免每次调用都重新读取和解析配置。
    # 修改环境变量或 .env 后，需要重启应用。
    return Settings()