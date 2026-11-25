from collections.abc import Generator

from sqlalchemy import create_engine,URL
from sqlalchemy.orm import sessionmaker,Session

from app.config import get_settings

settings = get_settings()

# URL.create 接收原始密码，不需要手动进行 URL 编码。
database_url = URL.create(
    drivername="postgresql",
    username=settings.db_user,
    password=settings.db_password.get_secret_value(),
    host=settings.db_host,
    port=settings.db_port,
    database=settings.db_name,
)

# Engine 管理连接池；创建 Engine 时通常还没有真正连接数据库。
# pool_pre_ping 在连接取出时检查有效性，帮助处理失效的空闲连接。
engine = create_engine(
    database_url,
    pool_pre_ping=True,
    connect_args={"application_name": 5},
)

# 这是创建 Session 的工厂，不是所有请求共用的 Session。
# 提交后保留已加载属性，方便后续构造响应。
SessionLocal = sessionmaker(
    bind=engine,
    expire_on_commit=False,  # 提交后保留已加载的属性
)

def get_db() -> Generator[Session, None, None]:
    # 每次依赖调用创建独立 Session，退出时自动关闭并释放连接。
    # 这里不自动 commit：业务事务由 Service 层决定。
    with SessionLocal() as session:
        yield session
