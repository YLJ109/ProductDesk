import psycopg
from fastapi import APIRouter, Response
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry

from app.core.config import get_settings

router = APIRouter(tags=["health"])


def _database_ready() -> bool:
    """独立短连接检查数据库，不占用业务连接池。"""
    settings = get_settings()
    try:
        with psycopg.connect(
            host=settings.db_host,
            port=settings.db_port,
            dbname=settings.db_name,
            user=settings.db_user,
            password=settings.db_password.get_secret_value(),
            connect_timeout=2,
            options="-c statement_timeout=1000",
            autocommit=True,
        ) as connection:
            return connection.execute("SELECT 1").fetchone() == (1,)
    except (psycopg.Error, OSError):
        return False


def _redis_ready() -> bool:
    """只读探测 Redis，退出时释放专属连接。"""
    settings = get_settings()
    try:
        with Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            db=settings.redis_db,
            socket_connect_timeout=1,
            socket_timeout=1,
            retry=Retry(NoBackoff(), 0),  # 健康探针不使用客户端默认指数重试。
        ) as client:
            return bool(client.ping())
    except (RedisError, OSError):
        return False


@router.get("/health")
@router.get("/health/live")
def health_check(response: Response) -> dict[str, str]:
    """存活检查不访问数据库或外部服务。"""
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ok"}


@router.get("/health/ready")
def readiness_check(response: Response) -> dict:
    """核心依赖不可用时返回 503，不暴露内部异常。"""
    checks = {"database": _database_ready(), "redis": _redis_ready()}
    ready = all(checks.values())
    response.status_code = 200 if ready else 503
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ready" if ready else "not_ready", "checks": checks}
