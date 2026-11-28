from logging.config import fileConfig  # 加载日志配置

from alembic import context  # Alembic 当前迁移环境

from app.core.database import Base, database_url, engine

# 导入模型，使表结构注册到 Base.metadata，供 Alembic 比较。
from app.models.membership import Membership  # noqa: F401
from app.models.product import Product  # noqa: F401
from app.models.user import User  # noqa: F401
from app.models.workspace import Workspace  # noqa: F401
from app.models.invitation import Invitation  # noqa: F401
from app.models.knowledge_base import KnowledgeBase  # noqa: F401
from app.models.document import Document  # noqa: F401
from app.models.document_version import DocumentVersion  # noqa: F401


# Alembic 加载 alembic.ini 后创建的配置对象。
config = context.config

# config_file_name 是配置文件路径；没有配置文件时可能为 None。
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# 后续新增模型后，必须在本文件中导入相应模型模块，
# 才能让模型定义执行并注册到 Base.metadata。
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    # 离线模式：生成 SQL 文本，不连接数据库。
    # 常用于先审阅 SQL，再交由其他流程执行。
    context.configure(
        # 接收 SQLAlchemy URL 对象，确定数据库方言。
        url=database_url,

        # 接收 MetaData 对象，用于描述目标表结构。
        target_metadata=target_metadata,

        # 将可支持的参数值直接渲染到 SQL 中，
        # 使输出脚本不依赖 Python 驱动再绑定参数。
        literal_binds=True,

        # SQL 参数占位符采用命名形式，例如 :name。
        dialect_opts={"paramstyle": "named"},
    )

    # 在离线模式下，事务边界会被输出为 SQL 文本。
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # 在线模式：从项目引擎获取真实连接。
    # with 结束时关闭 Connection，并将连接归还连接池。
    with engine.connect() as connection:
        context.configure(
            # 接收已经建立的 SQLAlchemy Connection。
            connection=connection,

            # 自动生成迁移时，用它与数据库当前结构比较。
            target_metadata=target_metadata,

            # 检测已有字段的数据类型变化。
            compare_type=True,
        )

        # PostgreSQL 支持事务性 DDL。
        # 常规迁移成功后提交，发生异常时回滚。
        with context.begin_transaction():
            context.run_migrations()


# --sql 表示离线生成 SQL；普通命令采用在线模式。
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()