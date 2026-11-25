from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# 根据当前文件定位 backend，避免启动目录变化导致找不到 .env。
BACKEND_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    app_name:str = "ProductDesk API"
    debug:bool = False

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