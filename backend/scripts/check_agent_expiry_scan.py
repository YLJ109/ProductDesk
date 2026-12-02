"""后台过期扫描验收；--live 使用 PostgreSQL 临时表，不修改业务记录。"""

import argparse
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.agent import run_service


def check_live():
    """临时表遮蔽同名业务表，仅验证扫描 SQL 和状态结果。"""
    from app.db.session import engine

    now = datetime.now(UTC)
    with engine.connect() as connection, connection.begin():
        connection.execute(text("CREATE TEMP TABLE conversations (id uuid PRIMARY KEY) ON COMMIT DROP"))
        connection.execute(
            text("""CREATE TEMP TABLE agent_runs (
            id uuid PRIMARY KEY, conversation_id uuid NOT NULL, status text NOT NULL,
            expires_at timestamptz, updated_at timestamptz, error_code text
        ) ON COMMIT DROP""")
        )
        rows = []
        for state, deadline in (
            ("pending", now - timedelta(seconds=1)),
            ("running", now - timedelta(seconds=1)),
            ("waiting", now - timedelta(seconds=1)),
            ("completed", now - timedelta(seconds=1)),
            ("waiting", now + timedelta(hours=1)),
            ("running", None),
        ):
            cid, rid = uuid4(), uuid4()
            connection.execute(text("INSERT INTO conversations VALUES (:cid)"), {"cid": cid})
            connection.execute(
                text("""INSERT INTO agent_runs (id, conversation_id, status, expires_at)
                VALUES (:rid, :cid, :status, :deadline)"""),
                dict(rid=rid, cid=cid, status=state, deadline=deadline),
            )
            rows.append((rid, state, deadline))
        with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
            assert run_service.expire_runs(session, limit=2) == 2
            assert run_service.expire_runs(session, limit=2) == 1
            assert run_service.expire_runs(session, limit=2) == 0
            for limit in (0, 501):
                try:
                    run_service.expire_runs(session, limit=limit)
                except ValueError:
                    pass
                else:
                    raise AssertionError("非法批量上限未拒绝")
        results = {row.id: row for row in connection.execute(text("SELECT * FROM agent_runs"))}
        for rid, original, deadline in rows:
            expected = (
                "expired"
                if original in ("pending", "running", "waiting") and deadline and deadline <= now
                else original
            )
            assert results[rid].status == expected
            if expected == "expired":
                assert results[rid].error_code == "execution_expired"
        print("通过：三种活动状态到期收尾、每批上限、重复扫描、终态/未来/无期限保护及参数校验。")
    print("临时表已自动移除；未修改业务数据，未测试队列投递或并发锁竞争。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not hasattr(run_service, "expire_runs"):
        raise SystemExit("请先保存 expire_runs；当前未验收后台扫描。")
    if args.live:
        check_live()
    else:
        parser.error("请加 --live 使用隔离临时表验证真实 PostgreSQL SQL")
