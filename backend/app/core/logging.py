"""API 与 Worker 共用的日志配置；不序列化请求或任务参数。"""

import logging
import os
import re
from contextvars import ContextVar
from logging.handlers import RotatingFileHandler
from time import gmtime

from pydantic import SecretStr

from app.common.utils.paths import resolve_project_path
from app.core.config import get_settings

request_id: ContextVar[str] = ContextVar("request_id", default="-")


class SafeFormatter(logging.Formatter):
    converter = gmtime  # 日志时间统一为 UTC

    def __init__(self, secrets: list[str]):
        super().__init__(
            "%(asctime)sZ %(levelname)s %(name)s pid=%(process)d request=%(request_id)s %(message)s",
            "%Y-%m-%dT%H:%M:%S",
        )
        self.secrets = sorted((value for value in secrets if value), key=len, reverse=True)

    def format(self, record: logging.LogRecord) -> str:
        record.request_id = request_id.get()
        rendered = super().format(record)
        for secret in self.secrets:
            rendered = rendered.replace(secret, "[REDACTED]")
        rendered = re.sub(
            r"(?i)(redis|rediss|postgresql(?:\+\w+)?|smtp)://[^\s/@]+:[^\s/@]+@", r"\1://[REDACTED]@", rendered
        )
        rendered = re.sub(
            r"(?i)(authorization|cookie|password|token|csrf_token|api_key)(\s*[:=]\s*)([^\s,;]+)",
            r"\1\2[REDACTED]",
            rendered,
        )
        return rendered


def configure_logging(component: str = "api") -> None:
    """重复调用替换已有处理器；文件按进程分开，避免多进程轮转竞争。"""
    settings = get_settings()
    secrets = [value.get_secret_value() for value in vars(settings).values() if isinstance(value, SecretStr)]
    formatter = SafeFormatter(secrets)
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if settings.log_to_file:
        directory = resolve_project_path(settings.log_directory)
        directory.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                directory / f"{component}-{os.getpid()}.log",
                maxBytes=settings.log_max_bytes,
                backupCount=settings.log_backup_count,
                encoding="utf-8",
            )
        )
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=settings.log_level, handlers=handlers, force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "celery", "celery.task"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True  # 请求由中间件记录，不输出原始 URL 查询参数
