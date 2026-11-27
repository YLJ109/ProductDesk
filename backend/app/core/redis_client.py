from redis import Redis

from app.core.config import get_settings

settings = get_settings()

redis_client = Redis(
    host=settings.redis_host,
    port=settings.redis_port,
    db=settings.redis_db,
    decode_responses=True,  # 响应解码为字符串
    socket_connect_timeout=3,
    socket_timeout=3,  # 读写超时，秒
)
