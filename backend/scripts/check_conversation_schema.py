"""离线检查对话迁移；--database 只读检查真实数据库结构。"""

import argparse
from io import StringIO

from alembic import command
from alembic.config import Config
from sqlalchemy import CheckConstraint, UniqueConstraint, inspect

from app.db import model_registry  # noqa: F401
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", action="store_true", help="只读检查已迁移的数据库")
    args = parser.parse_args()
    output = StringIO()
    command.upgrade(Config("alembic.ini", output_buffer=output), "b81a4c72d936:c92d6e13a704", sql=True)
    sql = output.getvalue()
    assert "DROP TABLE" not in sql
    tables = (Conversation.__table__, Message.__table__)
    for table in tables:
        assert f"CREATE TABLE {table.name}" in sql
        for foreign_key in table.foreign_keys:
            assert foreign_key.column is not None
    print("通过：两张表的增量 SQL 可生成，模型外键可解析；未执行建表")
    if not args.database:
        return

    from app.db.session import engine

    with engine.connect() as connection:
        inspector = inspect(connection)
        for table in tables:
            assert inspector.has_table(table.name), f"缺少表 {table.name}，请先运行 alembic upgrade head"
            columns = {column["name"]: column for column in inspector.get_columns(table.name)}
            assert set(columns) == set(table.columns.keys()), f"{table.name} 字段不一致"
            for column in table.columns:
                assert columns[column.name]["nullable"] == column.nullable, f"{column.name} 可空性不一致"
            checks = {item["name"] for item in inspector.get_check_constraints(table.name)}
            uniques = {tuple(item["column_names"]) for item in inspector.get_unique_constraints(table.name)}
            for constraint in table.constraints:
                if isinstance(constraint, CheckConstraint):
                    assert constraint.name in checks, f"缺少约束 {constraint.name}"
                if isinstance(constraint, UniqueConstraint):
                    assert tuple(constraint.columns.keys()) in uniques, "缺少唯一约束"
            indexes = {item["name"] for item in inspector.get_indexes(table.name)}
            assert {index.name for index in table.indexes} <= indexes, "缺少索引"
            actual_fks = {
                (tuple(fk["constrained_columns"]), fk["referred_table"], fk["options"].get("ondelete"))
                for fk in inspector.get_foreign_keys(table.name)
            }
            expected_fks = {((fk.parent.name,), fk.column.table.name, fk.ondelete) for fk in table.foreign_keys}
            assert expected_fks == actual_fks, "外键或删除行为不一致"
    print("通过：对话/消息表、字段可空性、约束、索引及外键删除行为；未写入数据")


if __name__ == "__main__":
    main()
