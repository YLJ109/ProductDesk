"""仅在隔离容器的随机 schema 中验证用量迁移升降级。"""

import importlib.util
import os
from pathlib import Path
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, text

from app.core.config import get_settings
from app.db import model_registry  # noqa: F401
from app.db.base import Base
from app.db.session import engine


def main():
    """不修改 public 下的业务数据和 Alembic 版本。"""
    if os.getenv("PLATFORM_TEST_ISOLATED") != "1" or get_settings().db_host != "postgres":
        raise SystemExit("仅允许在 productdesk-p8 隔离容器运行")
    path = Path("migrations/versions/f374c01d9526_add_model_call_usage.py")
    spec = importlib.util.spec_from_file_location("usage_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    schema = "p8_usage_" + uuid4().hex
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        test_engine = engine.execution_options(schema_translate_map={None: schema})
        tables = [table for table in Base.metadata.sorted_tables if table.name != "model_call_usage"]
        Base.metadata.create_all(test_engine, tables=tables)
        with engine.begin() as connection:
            connection.execute(text(f'SET LOCAL search_path TO "{schema}"'))
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
                columns = {
                    item["name"]: item for item in inspect(connection).get_columns("model_call_usage", schema=schema)
                }
                assert columns["total_tokens"]["nullable"]
                assert not columns["workspace_id"]["nullable"]
                checks = inspect(connection).get_check_constraints("model_call_usage", schema=schema)
                assert len(checks) == 5
                migration.downgrade()
                assert not inspect(connection).has_table("model_call_usage", schema=schema)
        print("PASS: 真实 PostgreSQL 随机 schema 迁移升级、字段/约束与回退通过")
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次迁移测试 schema")


if __name__ == "__main__":
    main()
