"""审批事务与检查点补齐验收；--live 创建并清理专属 PostgreSQL 测试记录。"""

import argparse
import asyncio
import inspect
import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from app.modules.agent import run_service
from app.modules.agent.exceptions import AgentRunConflictError
from app.modules.agent.schemas import AgentRunResume
from app.modules.tickets.schemas import TicketRead
from scripts.check_agent_run_service import RunServiceTests


class ResolutionTests(RunServiceTests):
    def setUp(self):
        super().setUp()
        self.run.status = "waiting"
        self.run.ticket_draft_id, self.run.draft_version = uuid4(), 3
        self.run.expires_at = datetime.now(UTC) + timedelta(hours=1)
        self.ticket = TicketRead(
            id=uuid4(),
            source_draft_id=self.run.ticket_draft_id,
            subject="测试",
            status="open",
            created_at=datetime.now(UTC),
        )
        self.confirm = self.mock(self.service, "confirm_ticket_draft", self.ticket)
        self.cancel = self.mock(self.service, "cancel_ticket_draft", None)

    def resolve(self, decision="confirm", version=3):
        return self.service.resolve_approval(
            self.session, AgentRunResume(decision=decision, draft_version=version), run_id=self.run.id, **self.scope
        )

    def test_confirm_uses_outer_transaction_and_fixed_draft(self):
        result = self.resolve()
        self.assertEqual((result.run.status, result.ticket.id), ("completed", self.ticket.id))
        self.assertEqual(self.confirm.call_args.kwargs["draft_id"], self.run.ticket_draft_id)
        self.assertFalse(self.confirm.call_args.kwargs["manage_transaction"])
        self.cancel.assert_not_called()

    def test_cancel_marks_run_and_calls_existing_service(self):
        result = self.resolve("cancel")
        self.assertEqual(result.run.status, "cancelled")
        self.assertIsNone(result.ticket)
        self.assertFalse(self.cancel.call_args.kwargs["manage_transaction"])
        self.confirm.assert_not_called()

    def test_same_decision_retries_but_opposite_is_rejected(self):
        first = self.resolve()
        self.run.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        self.assertEqual(self.resolve().ticket.id, first.ticket.id)
        with self.assertRaises(AgentRunConflictError):
            self.resolve("cancel")

    def test_expiry_and_wrong_version_prevent_ticket_action(self):
        with self.assertRaises(AgentRunConflictError):
            self.resolve(version=2)
        self.run.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with self.assertRaises(AgentRunConflictError):
            self.resolve()
        self.confirm.assert_not_called()


async def check_live():
    from sqlalchemy import delete, select, update
    from sqlalchemy.orm import Session

    from app.db import model_registry  # noqa: F401
    from app.db.checkpoints import async_checkpointer
    from app.db.session import engine
    from app.modules.agent import approval
    from app.modules.agent.models import AgentRun
    from app.modules.agent.schemas import AgentRunCreate
    from app.modules.auth.models.user import User
    from app.modules.conversations.exceptions import ConversationNotFoundError
    from app.modules.conversations.models.conversation import Conversation
    from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError
    from app.modules.knowledge.models.document import Document
    from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
    from app.modules.knowledge.models.document_version import DocumentVersion
    from app.modules.knowledge.models.knowledge_base import KnowledgeBase
    from app.modules.products.models.product import Product
    from app.modules.tickets.exceptions import TicketDraftConflictError
    from app.modules.tickets.models.ticket import Ticket
    from app.modules.tickets.models.ticket_draft import TicketDraft
    from app.modules.workspaces.exceptions import WorkspaceNotFoundError
    from app.modules.workspaces.models.membership import Membership
    from app.modules.workspaces.models.workspace import Workspace

    uid, other_uid, wid, kid, pid = (uuid4() for _ in range(5))
    conversations, drafts = [uuid4() for _ in range(4)], [uuid4() for _ in range(4)]
    runs = []
    doc_id, version_id, new_version_id, parent_id = (uuid4() for _ in range(4))
    identity = dict(workspace_id=wid, knowledge_base_id=kid, user_id=uid)
    confirm = AgentRunResume(decision="confirm", draft_version=3)
    cancel = AgentRunResume(decision="cancel", draft_version=3)

    def scope(index):
        return dict(**identity, conversation_id=conversations[index])

    def stored(index):
        with Session(engine) as session:
            run = session.get(AgentRun, runs[index])
            draft = session.get(TicketDraft, drafts[index])
            tickets = list(session.scalars(select(Ticket.id).where(Ticket.source_draft_id == drafts[index])))
            return run.status, draft.status, tickets

    try:
        with Session(engine) as session, session.begin():
            session.add_all(
                [User(id=value, email=f"p7-resolve-{value.hex}@example.invalid") for value in (uid, other_uid)]
            )
            session.flush()
            session.add(Workspace(id=wid, name="P7审批事务测试", owner_id=other_uid))
            session.flush()
            session.add_all(
                [
                    Membership(workspace_id=wid, user_id=value, role="owner" if value == other_uid else "member")
                    for value in (uid, other_uid)
                ]
            )
            session.add(KnowledgeBase(id=kid, workspace_id=wid, name="审批测试", visibility="workspace"))
            session.add(Product(id=pid, workspace_id=wid, sku=f"P7-{pid.hex}", name="审批验收产品"))
            session.flush()
            for cid, did in zip(conversations, drafts, strict=True):
                session.add(Conversation(id=cid, workspace_id=wid, knowledge_base_id=kid, created_by=uid, mode="agent"))
                session.add(
                    TicketDraft(
                        id=did,
                        workspace_id=wid,
                        knowledge_base_id=kid,
                        created_by=uid,
                        product_id=pid,
                        subject="审批验收",
                        description="本次专属测试",
                        evidence_ids=[],
                        version=3,
                        expires_at=datetime.now(UTC) + timedelta(hours=1),
                    )
                )
        async with async_checkpointer() as saver:
            for index in range(4):
                with Session(engine) as session:
                    run_id = run_service.create_run(session, AgentRunCreate(request_id=uuid4()), **scope(index)).id
                    runs.append(run_id)
                    run_service.claim_run(session, run_id=run_id, **scope(index))
                await approval.prepare_approval(saver, run_id=run_id, draft_id=drafts[index], **scope(index))

            results = await asyncio.gather(
                *[approval.resume_approval(saver, confirm, run_id=runs[0], **scope(0)) for _ in range(2)]
            )
            assert results[0].ticket.id == results[1].ticket.id
            assert stored(0) == ("completed", "confirmed", [results[0].ticket.id])
            print("通过 1/6：两个请求同时确认，仅一张售后单，执行与草稿终态一致。")

            outcomes = await asyncio.gather(
                approval.resume_approval(saver, confirm, run_id=runs[1], **scope(1)),
                approval.resume_approval(saver, cancel, run_id=runs[1], **scope(1)),
                return_exceptions=True,
            )
            assert sum(isinstance(item, AgentRunConflictError) for item in outcomes) == 1, outcomes
            status, draft_status, tickets = stored(1)
            assert (status, draft_status, len(tickets)) in (
                ("completed", "confirmed", 1),
                ("cancelled", "cancelled", 0),
            )
            state = await approval.create_approval_graph(saver).aget_state(
                {"configurable": {"thread_id": str(runs[1])}}
            )
            assert state.values["decision"] == ("confirm" if status == "completed" else "cancel")
            print("通过 2/6：确认与取消竞争只能接受一个决定，检查点与业务状态一致。")

            with patch.object(run_service, "AgentApprovalResult", side_effect=RuntimeError("模拟业务收尾失败")):
                try:
                    await approval.resume_approval(saver, confirm, run_id=runs[2], **scope(2))
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("没有触发事务失败")
            assert stored(2) == ("waiting", "pending", [])
            print("通过 3/6：建单后事务内失败，售后单、草稿、执行全部回滚。")

            real_flow = approval.create_approval_graph(saver)
            original = real_flow.ainvoke

            async def fail_resume(*args, **kwargs):
                raise RuntimeError("模拟检查点恢复失败")

            with (
                patch.object(real_flow, "ainvoke", fail_resume),
                patch.object(approval, "create_approval_graph", return_value=real_flow),
            ):
                try:
                    await approval.resume_approval(saver, confirm, run_id=runs[3], **scope(3))
                except RuntimeError:
                    pass
                else:
                    raise AssertionError("没有模拟检查点恢复失败")
            assert stored(3)[:2] == ("completed", "confirmed")
            existing_id = stored(3)[2][0]
            assert real_flow.ainvoke == original
            retried = await approval.resume_approval(saver, confirm, run_id=runs[3], **scope(3))
            assert retried.ticket.id == existing_id and stored(3)[2] == [existing_id]
            print("通过 4/6：业务提交后检查点恢复失败，重试补齐且不重复建单。")

            try:
                await approval.resume_approval(saver, confirm, run_id=runs[0], **dict(scope(0), user_id=other_uid))
            except ConversationNotFoundError:
                pass
            else:
                raise AssertionError("同空间其他用户读取或恢复了此执行")
            print("通过 5/6：其他成员即使知道执行编号也不能恢复。")

            with Session(engine) as session, session.begin():
                session.get(TicketDraft, drafts[0]).expires_at = datetime.now(UTC) - timedelta(minutes=1)
                session.get(AgentRun, runs[0]).expires_at = datetime.now(UTC) - timedelta(minutes=1)
            assert (await approval.resume_approval(saver, confirm, run_id=runs[0], **scope(0))).ticket.id == results[
                0
            ].ticket.id
            print("通过 6/6：已成功确认的重试可返回原单据，不重新执行过期申请。")

            # 第三份草稿仍处于等待状态；构造有效依据后逐项改变真实数据库条件。
            with Session(engine) as session, session.begin():
                session.add(
                    Document(
                        id=doc_id,
                        workspace_id=wid,
                        knowledge_base_id=kid,
                        filename="审批测试.txt",
                        content_hash="0" * 64,
                        size_bytes=10,
                    )
                )
                session.flush()
                for vid in (version_id, new_version_id):
                    session.add(
                        DocumentVersion(id=vid, document_id=doc_id, status="published", object_key=f"p7-test/{vid}")
                    )
                session.flush()
                session.get(Document, doc_id).active_version_id = version_id
                session.add(
                    DocumentParentChunk(id=parent_id, version_id=version_id, parent_index=0, content="审批验收专属资料")
                )
                session.get(TicketDraft, drafts[2]).evidence_ids = [str(parent_id)]

            async def rejected(expected):
                try:
                    await approval.resume_approval(saver, confirm, run_id=runs[2], **scope(2))
                except expected:
                    pass
                else:
                    raise AssertionError("失效条件下仍然允许审批")
                assert stored(2) == ("waiting", "pending", [])
                state = await approval.create_approval_graph(saver).aget_state(
                    {"configurable": {"thread_id": str(runs[2])}}
                )
                assert state.values.get("decision") is None

            with Session(engine) as session, session.begin():
                session.get(Membership, (wid, uid)).status = "removed"
            await rejected(WorkspaceNotFoundError)
            with Session(engine) as session, session.begin():
                session.get(Membership, (wid, uid)).status = "active"
                session.get(KnowledgeBase, kid).visibility = "managers"
            await rejected(KnowledgeBaseNotFoundError)
            with Session(engine) as session, session.begin():
                session.get(KnowledgeBase, kid).visibility = "workspace"
                session.get(Document, doc_id).deleted_at = datetime.now(UTC)
            await rejected(TicketDraftConflictError)
            with Session(engine) as session, session.begin():
                session.get(Document, doc_id).deleted_at = None
                session.get(Document, doc_id).active_version_id = new_version_id
            await rejected(TicketDraftConflictError)
            with Session(engine) as session, session.begin():
                session.get(Document, doc_id).active_version_id = version_id
                session.get(DocumentVersion, version_id).status = "ready"
            await rejected(TicketDraftConflictError)
            with Session(engine) as session, session.begin():
                session.get(DocumentVersion, version_id).status = "published"
                session.get(TicketDraft, drafts[2]).version = 4
            await rejected(TicketDraftConflictError)
            with Session(engine) as session, session.begin():
                session.get(TicketDraft, drafts[2]).version = 3
                session.get(TicketDraft, drafts[2]).expires_at = datetime.now(UTC) - timedelta(seconds=1)
            await rejected(TicketDraftConflictError)
            print("边界通过：成员移除、可见范围收紧、依据删除/换版/取消发布、草稿变更/到期，均无工单且检查点未推进。")
            with Session(engine) as session, session.begin():
                session.get(TicketDraft, drafts[2]).expires_at = datetime.now(UTC) + timedelta(hours=1)
            valid = await approval.resume_approval(saver, confirm, run_id=runs[2], **scope(2))
            assert stored(2) == ("completed", "confirmed", [valid.ticket.id])
            print("正向对照通过：恢复有效条件后，同一审批正常创建一张工单。")

    finally:
        try:
            if runs:
                async with async_checkpointer() as saver:
                    for run_id in runs:
                        await saver.adelete_thread(str(run_id))
        finally:
            with Session(engine) as session, session.begin():
                session.execute(delete(Ticket).where(Ticket.source_draft_id.in_(drafts)))
                session.execute(delete(AgentRun).where(AgentRun.conversation_id.in_(conversations)))
                session.execute(delete(TicketDraft).where(TicketDraft.id.in_(drafts)))
                session.execute(delete(Conversation).where(Conversation.id.in_(conversations)))
                session.execute(update(Document).where(Document.id == doc_id).values(active_version_id=None))
                session.execute(delete(DocumentParentChunk).where(DocumentParentChunk.id == parent_id))
                session.execute(delete(DocumentVersion).where(DocumentVersion.id.in_((version_id, new_version_id))))
                session.execute(delete(Document).where(Document.id == doc_id))
                session.execute(delete(Product).where(Product.id == pid))
                session.execute(delete(KnowledgeBase).where(KnowledgeBase.id == kid))
                session.execute(delete(Membership).where(Membership.workspace_id == wid))
                session.execute(delete(Workspace).where(Workspace.id == wid))
                session.execute(delete(User).where(User.id.in_((uid, other_uid))))
        print("本次专属售后单、草稿、执行、其他测试记录及检查点已清理。")


def main():
    from app.modules.agent import approval
    from app.modules.tickets.services.confirmation import confirm_ticket_draft

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="执行真实 PostgreSQL 事务、并发与故障补齐检查")
    args = parser.parse_args()
    if (
        not hasattr(approval, "resume_approval")
        or "manage_transaction" not in inspect.signature(confirm_ticket_draft).parameters
    ):
        raise SystemExit("请先保存本轮 Schema、售后事务选项、resolve_approval 和 resume_approval。")
    suite = unittest.TestSuite(ResolutionTests(name) for name in ResolutionTests.__dict__ if name.startswith("test_"))
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.live:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(check_live())


if __name__ == "__main__":
    main()
