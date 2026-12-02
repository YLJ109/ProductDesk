"""消息到审批执行的绑定检查；--live 使用专属数据库记录与官方检查点。"""

import argparse
import asyncio
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from app.modules.agent.exceptions import AgentRunConflictError
from scripts.check_agent_run_service import RunServiceTests


class MessageRunTests(RunServiceTests):
    def setUp(self):
        super().setUp()
        self.draft = SimpleNamespace(
            id=uuid4(), version=3, status="pending", expires_at=datetime.now(UTC) + timedelta(hours=1)
        )
        self.message = SimpleNamespace(status="completed", ticket_draft_id=self.draft.id)
        self.session.scalar.side_effect = [self.message, self.draft]

    def create(self):
        return self.service.get_or_create_message_run(self.session, request_id=self.data.request_id, **self.scope)

    def test_draft_comes_from_saved_message(self):
        result = self.create()
        self.assertEqual(
            (result.ticket_draft_id, result.request_id, result.status), (self.draft.id, self.data.request_id, "running")
        )
        self.assertTrue(self.conversation.call_args.kwargs["for_update"])

    def test_existing_run_is_returned_without_another_insert(self):
        self.run.ticket_draft_id = self.draft.id
        self.existing.return_value = self.run
        self.assertEqual(self.create().id, self.run.id)
        self.session.add.assert_not_called()

    def test_incomplete_message_cannot_create_run(self):
        self.message.status = "generating"
        with self.assertRaises(AgentRunConflictError):
            self.create()
        self.session.add.assert_not_called()

    def test_expired_draft_does_not_leave_active_run(self):
        self.draft.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with self.assertRaises(AgentRunConflictError):
            self.create()
        self.session.add.assert_not_called()

    def test_other_active_run_blocks_new_approval(self):
        self.active.return_value = self.run
        with self.assertRaises(AgentRunConflictError):
            self.create()
        self.session.add.assert_not_called()


async def check_live():
    from sqlalchemy import delete, select
    from sqlalchemy.orm import Session

    from app.common.utils.security import hash_password
    from app.db import model_registry  # noqa: F401
    from app.db.checkpoints import async_checkpointer
    from app.db.session import engine
    from app.modules.agent import approval, run_service
    from app.modules.agent.models import AgentRun
    from app.modules.agent.schemas import AgentRunCreate, AgentRunResume
    from app.modules.auth.models.user import User
    from app.modules.conversations import service as conversation_service
    from app.modules.conversations.models.conversation import Conversation
    from app.modules.conversations.schemas import MessageCreate
    from app.modules.knowledge.models.knowledge_base import KnowledgeBase
    from app.modules.products.models.product import Product
    from app.modules.tickets.models.ticket import Ticket
    from app.modules.tickets.models.ticket_draft import TicketDraft
    from app.modules.workspaces.models.membership import Membership
    from app.modules.workspaces.models.workspace import Workspace

    uid, wid, kid, cid, pid, did, request_id = (uuid4() for _ in range(7))
    scope = dict(workspace_id=wid, knowledge_base_id=kid, user_id=uid, conversation_id=cid)
    run_id = None
    try:
        with Session(engine) as session, session.begin():
            session.add(
                User(
                    id=uid,
                    email=f"p7-message-{uid.hex}@example.com",
                    password_hash=hash_password(uuid4().hex[:16] + "Aa1!"),
                )
            )
            session.flush()
            session.add(Workspace(id=wid, owner_id=uid, name="P7消息绑定验收"))
            session.flush()
            session.add(Membership(workspace_id=wid, user_id=uid, role="owner"))
            session.add(KnowledgeBase(id=kid, workspace_id=wid, name="消息绑定", visibility="workspace"))
            session.add(Product(id=pid, workspace_id=wid, sku=f"P7-{pid.hex}", name="消息测试产品"))
            session.flush()
            session.add(Conversation(id=cid, workspace_id=wid, knowledge_base_id=kid, created_by=uid, mode="agent"))
            session.add(
                TicketDraft(
                    id=did,
                    workspace_id=wid,
                    knowledge_base_id=kid,
                    created_by=uid,
                    product_id=pid,
                    subject="消息测试",
                    description="本次测试",
                    evidence_ids=[],
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
        with Session(engine) as session:
            conversation_service.start_turn(
                session, MessageCreate(request_id=request_id, content="整理售后草稿"), **scope
            )
        # 真实唯一索引下验证两种创建入口都能释放到期活动名额。
        old_request, next_request = uuid4(), uuid4()
        with Session(engine) as session:
            old = run_service.create_run(session, AgentRunCreate(request_id=old_request), **scope)
        with Session(engine) as session, session.begin():
            session.get(AgentRun, old.id).expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with Session(engine) as session:
            replacement = run_service.create_run(session, AgentRunCreate(request_id=next_request), **scope)
        with Session(engine) as session:
            retry = run_service.create_run(session, AgentRunCreate(request_id=old_request), **scope)
            assert retry.id == old.id and retry.status == "expired"
        with Session(engine) as session, session.begin():
            session.get(AgentRun, replacement.id).expires_at = datetime.now(UTC) - timedelta(seconds=1)
        async with async_checkpointer() as saver:
            try:
                await approval.prepare_message_approval(saver, request_id=request_id, **scope)
            except AgentRunConflictError:
                pass
            else:
                raise AssertionError("未完成的消息创建了审批")
            with Session(engine) as session:
                assert conversation_service.finish_turn(
                    session,
                    **scope,
                    request_id=request_id,
                    content="草稿已整理",
                    status="completed",
                    ticket_draft_id=did,
                )
            first = await approval.prepare_message_approval(saver, request_id=request_id, **scope)
            run_id = first.id
            assert first.status == "waiting" and first.ticket_draft_id == did
            with Session(engine) as session:
                assert session.get(AgentRun, replacement.id).status == "expired"
        async with async_checkpointer() as saver:
            again = await approval.prepare_message_approval(saver, request_id=request_id, **scope)
            assert again.id == run_id
            with Session(engine) as session:
                page = conversation_service.list_messages(session, **scope)
                assert page.items[-1].request_id == request_id and page.items[-1].draft.id == did
                records = session.scalars(select(AgentRun).where(AgentRun.conversation_id == cid)).all()
                assert len(records) == 3
                assert sum(record.status == "waiting" for record in records) == 1
            decision = await approval.resume_approval(
                saver, AgentRunResume(decision="confirm", draft_version=1), run_id=run_id, **scope
            )
            final = await approval.prepare_message_approval(saver, request_id=request_id, **scope)
            assert final.id == run_id and final.status == "completed"
            assert decision.ticket.source_draft_id == did
        print("通过：真实消息保存 → 草稿关联 → 同请求审批 → 重开连接找回 → 正式确认。")
        print("通过：两种创建入口收尾过期执行；旧请求重试保持原 expired 记录；只有一条活动执行。")
        print("通过：未完成消息拒绝准备；历史消息请求编号可找回原审批执行。")
    finally:
        try:
            if run_id is not None:
                async with async_checkpointer() as saver:
                    await saver.adelete_thread(str(run_id))
        finally:
            with Session(engine) as session, session.begin():
                session.execute(delete(Ticket).where(Ticket.source_draft_id == did))
                session.execute(delete(AgentRun).where(AgentRun.conversation_id == cid))
                session.execute(delete(Conversation).where(Conversation.id == cid))
                session.execute(delete(TicketDraft).where(TicketDraft.id == did))
                session.execute(delete(Product).where(Product.id == pid))
                session.execute(delete(KnowledgeBase).where(KnowledgeBase.id == kid))
                session.execute(delete(Membership).where(Membership.workspace_id == wid))
                session.execute(delete(Workspace).where(Workspace.id == wid))
                session.execute(delete(User).where(User.id == uid))
        print("本次专属消息、执行、售后单、其他测试记录与检查点已清理。")


def main():
    from app.modules.agent import run_service

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="执行真实 PostgreSQL 消息与审批联动")
    args = parser.parse_args()
    if not hasattr(run_service, "get_or_create_message_run"):
        raise SystemExit("请先保存本轮消息执行绑定和 prepare_message_approval。")
    suite = unittest.TestSuite(MessageRunTests(name) for name in MessageRunTests.__dict__ if name.startswith("test_"))
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.live:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(check_live())


if __name__ == "__main__":
    main()
