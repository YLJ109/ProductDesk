"""只读检查父片段表的数据库迁移结果。"""

from sqlalchemy import inspect

from app.db.session import engine


def main() -> None:
    inspector = inspect(engine)
    table = "document_parent_chunks"
    assert inspector.has_table(table), "父片段表尚未创建，请先执行迁移"
    columns = {column["name"]: column for column in inspector.get_columns(table)}
    required = {"id", "version_id", "parent_index", "title", "content", "created_at"}
    assert required <= columns.keys(), "父片段表缺少字段"
    assert all(not columns[name]["nullable"] for name in required), "必要字段应为非空"
    assert inspector.get_pk_constraint(table)["constrained_columns"] == ["id"], "主键不匹配"
    foreign_keys = inspector.get_foreign_keys(table)
    assert any(
        key["constrained_columns"] == ["version_id"]
        and key["referred_table"] == "document_versions"
        and key["referred_columns"] == ["id"]
        and key["options"].get("ondelete") == "RESTRICT"
        for key in foreign_keys
    ), "缺少版本外键或删除限制"
    unique_keys = inspector.get_unique_constraints(table)
    assert any(key["column_names"] == ["version_id", "parent_index"] for key in unique_keys), "缺少版本内序号唯一约束"
    checks = {check["name"] for check in inspector.get_check_constraints(table)}
    assert {"ck_parent_chunks_index", "ck_parent_chunks_content"} <= checks, "缺少序号或正文检查约束"
    print("通过：父片段表、字段、主键、外键、唯一约束和检查约束已创建；未修改数据")


if __name__ == "__main__":
    main()
