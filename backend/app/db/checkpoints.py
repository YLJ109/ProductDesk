from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool, ConnectionPool

from app.core.config import get_settings


def checkpoint_conninfo() -> str:
    """复用数据库配置，检查点使用独立命名空间。"""
    settings = get_settings()
    return make_conninfo(
        host=settings.db_host,
        port=settings.db_port,
        dbname=settings.db_name,
        user=settings.db_user,
        password=settings.db_password.get_secret_value(),
        connect_timeout=5,
        options="-c search_path=agent_checkpoints",
    )


@contextmanager
def sync_checkpointer() -> Iterator[PostgresSaver]:
    """同步脚本使用，退出上下文时关闭连接池。"""
    kwargs = dict(autocommit=True, row_factory=dict_row, prepare_threshold=0)
    with ConnectionPool(checkpoint_conninfo(), kwargs=kwargs, open=False) as pool:
        pool.wait()
        yield PostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))


@asynccontextmanager
async def async_checkpointer() -> AsyncIterator[AsyncPostgresSaver]:
    """异步服务使用，连接池必须在当前事件循环内创建。"""
    kwargs = dict(autocommit=True, row_factory=dict_row, prepare_threshold=0)
    async with AsyncConnectionPool(checkpoint_conninfo(), kwargs=kwargs, open=False) as pool:
        await pool.wait()
        yield AsyncPostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
