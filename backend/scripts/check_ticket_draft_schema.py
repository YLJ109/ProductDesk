"""检查草稿迁移；默认离线，--database 只读核对真实表结构。"""

import argparse
from io import StringIO

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.db import model_registry  # noqa: F401
from app.modules.tickets.models.ticket_draft import TicketDraft


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", action="store_true", help="只读检查已迁移的数据库")
    args = parser.parse_args()
    output = StringIO()
    config = Config("alembic.ini", output_buffer=output)
    # 只生成本次增量 SQL，不连接数据库、不执行建表。
    command.upgrade(config, "974b9a26843b:b81a4c72d936", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE ticket_drafts" in sql
    assert "DROP TABLE" not in sql
    for foreign_key in TicketDraft.__table__.foreign_keys:
        assert foreign_key.column is not None  # 检查模型注册和外键目标能否解析。
    print("通过：增量迁移 SQL 可生成，模型外键可解析；尚未执行迁移")
    if not args.database:
        return

    from app.db.session import engine

    with engine.connect() as connection:
        inspector = inspect(connection)
        assert inspector.has_table("ticket_drafts"), "草稿表不存在，请先执行 alembic upgrade head"
        columns = {item["name"]: item for item in inspector.get_columns("ticket_drafts")}
        for column in TicketDraft.__table__.columns:
            assert column.name in columns, f"缺少字段：{column.name}"
            assert columns[column.name]["nullable"] == column.nullable, f"字段可空性不一致：{column.name}"
        checks = {item["name"] for item in inspector.get_check_constraints("ticket_drafts")}
        assert {"ck_ticket_drafts_status", "ck_ticket_drafts_version"} <= checks
        assert len(inspector.get_foreign_keys("ticket_drafts")) == 4
    print("通过：数据库草稿表、字段可空性、状态/版本约束及四个外键存在；未写入数据")


if __name__ == "__main__":
    main()
