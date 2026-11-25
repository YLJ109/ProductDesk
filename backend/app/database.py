from collections.abc import Generator

from sqlalchemy import create_engine,URL
from sqlalchemy.orm import sessionmaker,Session

from app.config import get_settings

from sqlalchemy.orm import DeclarativeBase,Session,sessionmaker

class Base(DeclarativeBase):
    # 后续所有 ORM 模型都继承这个 Base。
    # Base.metadata 会收集这些模型对应的表、字段和约束定义，
    # Alembic 使用它与数据库现状比较，生成迁移草稿。
    pass

settings = get_settings()

# URL.create 接收原始密码，不需要手动进行 URL 编码。
database_url = URL.create(
    # 明确使用 psycopg 3 驱动，与已安装的 psycopg[binary] 对应。
    # 只写 postgresql 会使用 SQLAlchemy 的默认驱动选择。
    drivername="postgresql+psycopg",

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

    # connect_args 的内容会传给数据库驱动。
    # connect_timeout：建立连接的超时时间，整数，单位为秒。
    connect_args={"connect_timeout": 5},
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
