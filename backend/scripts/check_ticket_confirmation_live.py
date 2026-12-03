"""真实 PostgreSQL 并发检查；仅清理本次生成编号的数据，不调用模型。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import sessionmaker

from app.db import model_registry  # noqa: F401
from app.db.session import database_url
from app.modules.auth.models.user import User
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.products.models.product import Product
from app.modules.tickets.exceptions import TicketDraftConflictError
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.tickets.schemas import TicketDraftAction
from app.modules.tickets.services.confirmation import cancel_ticket_draft, confirm_ticket_draft
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def check_database():
    # 独立连接池与超时，避免测试卡住或改变应用连接的设置。
    engine = create_engine(
        database_url, connect_args={"connect_timeout": 5, "options": "-c lock_timeout=5000 -c statement_timeout=15000"}
    )
    sessions = sessionmaker(engine, expire_on_commit=False)
    user_id, workspace_id, base_id, product_id = [uuid4() for _ in range(4)]
    draft_ids = [uuid4() for _ in range(3)]
    scope = dict(workspace_id=workspace_id, knowledge_base_id=base_id, user_id=user_id)
    data = TicketDraftAction(version=1)
    print(f"测试空间：{workspace_id}；测试用户：{user_id}", flush=True)

    def act(action, draft_id, barrier=None):
        # 每个线程使用独立 Session；屏障让两个请求一起开始。
        with sessions() as session:
            if barrier is not None:
                barrier.wait(timeout=10)
            try:
                result = action(session, data, **scope, draft_id=draft_id)
                return "ok", result.id
            except TicketDraftConflictError:
                return "conflict", None

    def race(first, second, draft_id):
        barrier = Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            left = pool.submit(act, first, draft_id, barrier)
            right = pool.submit(act, second, draft_id, barrier)
            return left.result(timeout=25), right.result(timeout=25)

    def stored(draft_id):
        with sessions() as session:
            draft = session.get(TicketDraft, draft_id)
            tickets = list(session.scalars(select(Ticket.id).where(Ticket.source_draft_id == draft_id)))
            return draft.status, tickets

    try:
        with sessions.begin() as session:
            session.add(User(id=user_id, email=f"ticket-check-{user_id.hex}@example.com"))
            session.flush()
            session.add(Workspace(id=workspace_id, name="售后并发验收", owner_id=user_id))
            session.flush()
            session.add(Membership(workspace_id=workspace_id, user_id=user_id, role="owner"))
            session.add(KnowledgeBase(id=base_id, workspace_id=workspace_id, name="售后验收", visibility="workspace"))
            session.add(Product(id=product_id, workspace_id=workspace_id, sku="CHECK-TICKET", name="验收设备"))
            session.flush()
            for draft_id in draft_ids:
                session.add(
                    TicketDraft(
                        id=draft_id,
                        workspace_id=workspace_id,
                        knowledge_base_id=base_id,
                        created_by=user_id,
                        product_id=product_id,
                        subject="并发验收",
                        description="本次测试专属数据",
                        evidence_ids=[],
                        expires_at=datetime.now(UTC) + timedelta(minutes=10),
                    )
                )

        first, second = race(confirm_ticket_draft, confirm_ticket_draft, draft_ids[0])
        assert first[0] == second[0] == "ok", (first, second)
        assert first[1] == second[1], "重复确认返回了不同售后单"
        status, tickets = stored(draft_ids[0])
        assert status == "confirmed" and tickets == [first[1]], (status, tickets)
        assert act(cancel_ticket_draft, draft_ids[0])[0] == "conflict", "已确认草稿仍能取消"
        print("通过：独立连接同时确认，只创建一张售后单；已确认不能取消")

        confirmed, cancelled = race(confirm_ticket_draft, cancel_ticket_draft, draft_ids[1])
        assert sorted([confirmed[0], cancelled[0]]) == ["conflict", "ok"], (confirmed, cancelled)
        status, tickets = stored(draft_ids[1])
        if confirmed[0] == "ok":
            assert status == "confirmed" and tickets == [confirmed[1]], (status, tickets)
        else:
            assert status == "cancelled" and not tickets, (status, tickets)
            assert act(confirm_ticket_draft, draft_ids[1])[0] == "conflict", "已取消草稿仍能确认"
            assert act(cancel_ticket_draft, draft_ids[1])[0] == "ok", "重复取消应保持成功"
        print(f"通过：确认与取消竞争，最终状态 {status}，售后单数量 {len(tickets)}")

        assert act(cancel_ticket_draft, draft_ids[2])[0] == "ok"
        assert act(cancel_ticket_draft, draft_ids[2])[0] == "ok", "重复取消应保持成功"
        assert act(confirm_ticket_draft, draft_ids[2])[0] == "conflict", "已取消草稿仍能确认"
        assert stored(draft_ids[2]) == ("cancelled", []), "取消后不应产生售后单"
        print("通过：重复取消保持成功，已取消草稿不能确认")
        print("注意：同步起跑不保证每次发生锁等待；此脚本不验证 HTTP、页面或云端模型")
    finally:
        try:
            # 并发测试必须提交数据才能跨连接读取，结束后按专属编号逆序清理。
            with sessions.begin() as session:
                session.execute(delete(Ticket).where(Ticket.source_draft_id.in_(draft_ids)))
                session.execute(delete(TicketDraft).where(TicketDraft.id.in_(draft_ids)))
                session.execute(delete(Product).where(Product.id == product_id))
                session.execute(delete(KnowledgeBase).where(KnowledgeBase.id == base_id))
                session.execute(delete(Membership).where(Membership.workspace_id == workspace_id))
                session.execute(delete(Workspace).where(Workspace.id == workspace_id))
                session.execute(delete(User).where(User.id == user_id))
            print("已清理本次专属测试数据")
        finally:
            engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="在 .env 指定的数据库创建临时数据并清理")
    args = parser.parse_args()
    if not args.run:
        print("运行方式：uv run python -X utf8 -m tests.unit.legacy.check_ticket_confirmation_live --run")
        print("需要 PostgreSQL；会提交专属测试数据后清理，无需 API、Redis、Worker 或模型")
        return
    check_database()


if __name__ == "__main__":
    main()
