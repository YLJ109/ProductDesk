# Redis：客户端对象，负责执行命令并管理连接池。
from redis import Redis

from app.config import get_settings


settings = get_settings()

redis_client = Redis(
    host=settings.redis_host,
    port=settings.redis_port,
    db=settings.redis_db,

    # decode_responses（解码响应）：
    # 将 Redis 返回的字节数据转成 Python 字符串。
    decode_responses=True,

    # 建立连接最多等待 3 秒。
    socket_connect_timeout=3,

    # 已建立连接后的读写操作最多等待 3 秒。
    socket_timeout=3,
)