"""确认图与业务记录绑定检查；--live 使用真实 PostgreSQL 专属测试数据。"""

import argparse
import asyncio
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver

from app.modules.agent import run_service
from app.modules.agent.exceptions import AgentRunConflictError
from scripts.check_agent_run_service import RunServiceTests


class BindingTests(RunServiceTests):
    def setUp(self):
        super().setUp()
        self.run.status = "running"
        self.draft = SimpleNamespace(
            id=uuid4(), version=3, status="pending", expires_at=datetime.now(UTC) + timedelta(hours=1)
        )
        self.session.scalar.return_value = self.draft

    def bind(self, draft_id=None):
        return self.service.mark_waiting(
            self.session, run_id=self.run.id, draft_id=draft_id or self.draft.id, **self.scope
        )

    def test_same_binding_does_not_rewrite_or_extend_deadline(self):
        first = self.bind()
        second = self.bind()
        self.assertEqual(
            (first.id, first.draft_version, first.expires_at), (second.id, second.draft_version, second.expires_at)
        )
        self.assertEqual(self.session.flush.call_count, 1)

    def test_bound_draft_cannot_be_replaced(self):
        self.bind()
        with self.assertRaises(AgentRunConflictError):
            self.bind(uuid4())
        self.assertEqual(self.run.ticket_draft_id, self.draft.id)

    def test_changed_version_is_not_silently_rebound(self):
        self.bind()
        self.draft.version = 4
        with self.assertRaises(AgentRunConflictError):
            self.bind()
        self.assertEqual(self.run.draft_version, 3)


class PreparationTests(unittest.IsolatedAsyncioTestCase):
    async def test_retry_reuses_database_run_id_and_same_interrupt(self):
        from app.modules.agent import approval

        run = SimpleNamespace(id=uuid4(), ticket_draft_id=uuid4(), draft_version=3)
        scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), conversation_id=uuid4())
        saver = InMemorySaver()
        with (
            patch.object(approval, "SessionLocal", MagicMock()),
            patch.object(approval, "mark_waiting", return_value=run),
        ):
            await approval.prepare_approval(saver, run_id=run.id, draft_id=run.ticket_draft_id, **scope)
            config = {"configurable": {"thread_id": str(run.id)}}
            first = await approval.create_approval_graph(saver).aget_state(config)
            await approval.prepare_approval(saver, run_id=run.id, draft_id=run.ticket_draft_id, **scope)
            second = await approval.create_approval_graph(saver).aget_state(config)
        self.assertEqual(first.config, second.config)
        self.assertEqual(str(second.values["draft_id"]), str(run.ticket_draft_id))
        self.assertEqual(second.next, ("approval",))

    async def test_permission_failure_creates_no_checkpoint(self):
        from app.modules.agent import approval

        run_id = uuid4()
        saver = InMemorySaver()
        with (
            patch.object(approval, "SessionLocal", MagicMock()),
            patch.object(approval, "mark_waiting", side_effect=AgentRunConflictError("不可绑定")),
        ):
            with self.assertRaises(AgentRunConflictError):
                await approval.prepare_approval(
                    saver,
                    run_id=run_id,
                    draft_id=uuid4(),
                    workspace_id=uuid4(),
                    knowledge_base_id=uuid4(),
                    user_id=uuid4(),
                    conversation_id=uuid4(),
                )
        self.assertIsNone(await saver.aget_tuple({"configurable": {"thread_id": str(run_id)}}))


async def check_live():
    from sqlalchemy import delete
    from sqlalchemy.orm import Session

    from app.db import model_registry  # noqa: F401
    from app.db.checkpoints import async_checkpointer
    from app.db.session import engine
    from app.modules.agent import approval
    from app.modules.agent.models import AgentRun
    from app.modules.agent.schemas import AgentRunCreate
    from app.modules.auth.models.user import User
    from app.modules.conversations.models.conversation import Conversation
    from app.modules.knowledge.models.knowledge_base import KnowledgeBase
    from app.modules.products.models.product import Product
    from app.modules.tickets.models.ticket_draft import TicketDraft
    from app.modules.workspaces.models.membership import Membership
    from app.modules.workspaces.models.workspace import Workspace

    uid, wid, kid, cid, pid, did = (uuid4() for _ in range(6))
    scope = dict(workspace_id=wid, knowledge_base_id=kid, user_id=uid, conversation_id=cid)
    run_id = None
    try:
        with Session(engine) as session, session.begin():
            session.add(User(id=uid, email=f"p7-bind-{uid.hex}@example.invalid"))
            session.flush()
            session.add(Workspace(id=wid, owner_id=uid, name="P7绑定验收"))
            session.flush()
            session.add(Membership(workspace_id=wid, user_id=uid, role="owner"))
            session.add(KnowledgeBase(id=kid, workspace_id=wid, name="绑定测试", visibility="workspace"))
            session.add(Product(id=pid, workspace_id=wid, sku=f"P7-{pid.hex}", name="绑定测试产品"))
            session.flush()
            session.add(Conversation(id=cid, workspace_id=wid, knowledge_base_id=kid, created_by=uid, mode="agent"))
            session.add(
                TicketDraft(
                    id=did,
                    workspace_id=wid,
                    knowledge_base_id=kid,
                    created_by=uid,
                    product_id=pid,
                    subject="绑定测试",
                    description="测试用",
                    evidence_ids=[],
                    version=3,
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
        with Session(engine) as session:
            run_id = run_service.create_run(session, AgentRunCreate(request_id=uuid4()), **scope).id
        with Session(engine) as session:
            run_service.claim_run(session, run_id=run_id, **scope)
            run_service.mark_waiting(session, run_id=run_id, draft_id=did, **scope)
        # 模拟 SQL 已提交但尚未创建检查点，然后通过重试补齐。
        async with async_checkpointer() as saver:
            assert await saver.aget_tuple({"configurable": {"thread_id": str(run_id)}}) is None
            record = await approval.prepare_approval(saver, run_id=run_id, draft_id=did, **scope)
            first = await approval.create_approval_graph(saver).aget_state({"configurable": {"thread_id": str(run_id)}})
            assert record.status == "waiting" and record.draft_version == 3
        async with async_checkpointer() as saver:
            await approval.prepare_approval(saver, run_id=run_id, draft_id=did, **scope)
            second = await approval.create_approval_graph(saver).aget_state(
                {"configurable": {"thread_id": str(run_id)}}
            )
            assert first.config == second.config and second.next == ("approval",)
        print("通过：真实执行编号绑定、SQL 后断点补齐、重开连接重试不重复初始化。")
        with Session(engine) as session, session.begin():
            session.get(TicketDraft, did).version = 4
        async with async_checkpointer() as saver:
            try:
                await approval.prepare_approval(saver, run_id=run_id, draft_id=did, **scope)
            except AgentRunConflictError:
                pass
            else:
                raise AssertionError("草稿变更后被静默重新绑定")
        print("通过：真实草稿版本变更后拒绝重新绑定。")
    finally:
        try:
            if run_id is not None:
                async with async_checkpointer() as saver:
                    await saver.adelete_thread(str(run_id))
        finally:
            with Session(engine) as session, session.begin():
                session.execute(delete(AgentRun).where(AgentRun.conversation_id == cid))
                session.execute(delete(TicketDraft).where(TicketDraft.id == did))
                session.execute(delete(Conversation).where(Conversation.id == cid))
                session.execute(delete(Product).where(Product.id == pid))
                session.execute(delete(KnowledgeBase).where(KnowledgeBase.id == kid))
                session.execute(delete(Membership).where(Membership.workspace_id == wid))
                session.execute(delete(Workspace).where(Workspace.id == wid))
                session.execute(delete(User).where(User.id == uid))
        print("本次专属业务记录及检查点已清理，没有创建正式售后单。")


def main():
    import importlib.util

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="使用真实 PostgreSQL 专属记录验收绑定")
    args = parser.parse_args()
    if importlib.util.find_spec("app.modules.agent.approval") is None:
        raise SystemExit("请先替换 mark_waiting，并保存 agent/approval.py。")
    suite = unittest.TestSuite([BindingTests(name) for name in BindingTests.__dict__ if name.startswith("test_")])
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(PreparationTests))
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.live:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(check_live())


if __name__ == "__main__":
    main()
