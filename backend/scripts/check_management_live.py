"""管理闭环真实 PostgreSQL 验收；仅创建和清理本次 UUID 夹具，不调用邮件/模型。"""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401
from app.db.session import engine
from app.modules.agent import run_service
from app.modules.agent.models import AgentRun
from app.modules.agent.schemas import AgentRunCreate
from app.modules.auth.models.user import User
from app.modules.conversations import service as conversations
from app.modules.conversations.exceptions import ConversationNotFoundError
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.conversations.schemas import ConversationCreate, MessageCreate
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.services.management import manage_resource
from app.modules.products.models.product import Product
from app.modules.tickets.exceptions import TicketDraftConflictError, TicketDraftNotFoundError
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_activity import TicketActivity
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.tickets.schemas import TicketUpdate
from app.modules.tickets.services import management as tickets
from app.modules.workspaces.exceptions import (
    InvitationInvalidError,
    WorkspaceOwnerProtectedError,
    WorkspacePermissionError,
)
from app.modules.workspaces.models.invitation import Invitation
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.schemas.invitation import InvitationCreate
from app.modules.workspaces.services import invitation as invites
from app.modules.workspaces.services import workspace as spaces


def call(function, *args, **kwargs):
    """每次调用使用独立会话，覆盖实际提交与权限复核。"""
    with Session(engine) as session:
        return function(session, *args, **kwargs)


def rejected(exception, function, *args, **kwargs):
    """指定异常未发生即验收失败。"""
    try:
        call(function, *args, **kwargs)
    except exception:
        return
    raise AssertionError(f"{function.__name__} 未拒绝越权或非法操作")


def main():
    """验证身份、生命周期、撤销邀请、所有权和工单版本冲突。"""
    owner, admin, member, outsider = [uuid4() for _ in range(4)]
    wid, kid, pid, docid, vid, parentid, did, tid = [uuid4() for _ in range(8)]
    identities = dict(workspace_id=wid, user_id=owner)
    scope = dict(**identities, knowledge_base_id=kid)
    try:
        with Session(engine) as session, session.begin():
            for uid in (owner, admin, member, outsider):
                session.add(User(id=uid, email=f"mgmt-{uid.hex}@example.com", password_hash="unused-test-hash"))
            session.flush()
            session.add(Workspace(id=wid, name="管理闭环专属测试", owner_id=owner))
            session.flush()
            session.add_all(
                [
                    Membership(workspace_id=wid, user_id=uid, role=role)
                    for uid, role in ((owner, "owner"), (admin, "admin"), (member, "member"))
                ]
            )
            session.add(KnowledgeBase(id=kid, workspace_id=wid, name="测试资料", visibility="workspace"))
            session.add(Product(id=pid, workspace_id=wid, sku=f"MG-{pid.hex}", name="测试设备"))
            session.flush()
            session.add(
                Document(
                    id=docid,
                    workspace_id=wid,
                    knowledge_base_id=kid,
                    filename="original.md",
                    content_hash="a" * 64,
                    size_bytes=10,
                )
            )
            session.flush()
            session.add(DocumentVersion(id=vid, document_id=docid, object_key="test-no-file", status="published"))
            session.flush()
            session.add(
                DocumentParentChunk(id=parentid, version_id=vid, parent_index=0, title="测试", content="测试正文")
            )
            session.get(Document, docid).active_version_id = vid
            session.add(
                Job(workspace_id=wid, document_version_id=vid, type="index_document", status="running", attempt=1)
            )
            session.add(
                TicketDraft(
                    id=did,
                    workspace_id=wid,
                    knowledge_base_id=kid,
                    created_by=owner,
                    product_id=pid,
                    subject="测试售后",
                    description="测试",
                    evidence_ids=[],
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
            session.flush()
            session.add(
                Ticket(
                    id=tid,
                    source_draft_id=did,
                    workspace_id=wid,
                    knowledge_base_id=kid,
                    created_by=owner,
                    product_id=pid,
                    subject="测试售后",
                    description="测试",
                    evidence_ids=[],
                )
            )
        conversation_ids = []
        for mode in ("knowledge", "agent"):
            record = call(conversations.create_conversation, ConversationCreate(mode=mode), **scope)
            conversation_ids.append(record.id)
            renamed = call(conversations.manage_conversation, conversation_id=record.id, title="重命名验证", **scope)
            assert renamed.id == record.id and renamed.title == "重命名验证"
            rejected(
                ConversationNotFoundError,
                conversations.manage_conversation,
                conversation_id=record.id,
                title="越权",
                **dict(scope, user_id=admin),
            )
        cid = conversation_ids[1]
        request = uuid4()
        call(
            conversations.start_turn,
            MessageCreate(request_id=request, content="生成中删除测试"),
            conversation_id=cid,
            **scope,
        )
        run = call(run_service.create_run, AgentRunCreate(request_id=request), conversation_id=cid, **scope)
        call(run_service.claim_run, run_id=run.id, conversation_id=cid, **scope)
        call(run_service.mark_waiting, run_id=run.id, draft_id=did, conversation_id=cid, **scope)
        call(conversations.manage_conversation, conversation_id=cid, delete=True, **scope)
        rejected(
            ConversationNotFoundError,
            conversations.finish_turn,
            conversation_id=cid,
            request_id=request,
            content="迟到结果",
            status="completed",
            **scope,
        )
        with Session(engine) as session:
            assert session.get(AgentRun, run.id).status == "cancelled"
            assert (
                session.scalar(
                    select(Message.status).where(Message.conversation_id == cid, Message.role == "assistant")
                )
                == "stopped"
            )
            assert session.get(Ticket, tid) is not None
        print("通过 1/5：两类对话改名、仅本人管理、删除阻止迟到写入、保留正式工单。")
        renamed = call(manage_resource, document_id=docid, name="展示标题", **scope)
        assert renamed.filename == "original.md" and renamed.display_name == "展示标题"
        rejected(
            WorkspacePermissionError, manage_resource, document_id=docid, name="越权", **dict(scope, user_id=member)
        )
        call(manage_resource, document_id=docid, delete=True, **scope)
        with Session(engine) as session:
            assert session.get(Document, docid).active_version_id is None
            assert (
                document_repository.get_parent_chunks(
                    session, workspace_id=wid, knowledge_base_id=kid, parent_ids=[parentid]
                )
                == []
            )
            assert session.scalar(select(Job.status).where(Job.document_version_id == vid)) == "failed"
        print("通过 2/5：文档展示名与原名分离、删除后父正文过滤及作业失效。")
        # 邮件发送替换为本地捕获；凭证生成、摘要保存和接受逻辑均真实执行。
        first, token = call(
            invites.create_invitation, InvitationCreate(email=f"mgmt-{outsider.hex}@example.com"), **identities
        )
        call(invites.revoke_invitation, invitation_id=first.id, **identities)
        rejected(InvitationInvalidError, invites.accept_invitation, token, user_id=outsider)
        with patch.object(invites.mailer, "send_workspace_invitation") as mail:
            second = call(invites.resend_invitation, invitation_id=first.id, **identities)
            new_token = mail.call_args.kwargs["invitation_url"].rsplit("/", 1)[-1]
            assert second.id != first.id
        accepted = call(invites.accept_invitation, new_token, user_id=outsider)
        assert accepted.accepted_at is not None
        rejected(WorkspaceOwnerProtectedError, spaces.leave_workspace, **identities)
        call(spaces.leave_workspace, workspace_id=wid, user_id=outsider)
        print("通过 3/5：撤销拒绝旧凭证、重新邀请并接受、成员退出与所有者保护。")
        rejected(TicketDraftNotFoundError, tickets.read_ticket, ticket_id=tid, workspace_id=wid, user_id=member)
        first_ticket = call(
            tickets.update_ticket, TicketUpdate(version=1, assigned_to=member), ticket_id=tid, **identities
        )
        processed = call(
            tickets.update_ticket,
            TicketUpdate(version=first_ticket.version, status="processing", note="已接单"),
            ticket_id=tid,
            workspace_id=wid,
            user_id=member,
        )
        rejected(
            TicketDraftConflictError,
            tickets.update_ticket,
            TicketUpdate(version=1, status="closed", note="旧版本"),
            ticket_id=tid,
            **identities,
        )
        closed = call(
            tickets.update_ticket,
            TicketUpdate(version=processed.version, status="closed", note="问题已解决"),
            ticket_id=tid,
            workspace_id=wid,
            user_id=member,
        )
        detail = call(tickets.read_ticket, ticket_id=tid, **identities)
        assert closed.status == "closed" and len(detail.activities) == 3
        print("通过 4/5：工单私有范围、负责人处理、版本冲突与追加记录原子提交。")
        rejected(WorkspacePermissionError, spaces.manage_workspace, delete=True, workspace_id=wid, user_id=admin)
        call(manage_resource, name="新知识库名", **scope)
        call(manage_resource, delete=True, **scope)
        assert call(tickets.read_ticket, ticket_id=tid, **identities).id == tid
        call(spaces.manage_workspace, name="空间新名称", **identities)
        transferred = call(spaces.transfer_workspace, target_user_id=member, **identities)
        assert transferred.owner_id == member
        rejected(WorkspacePermissionError, spaces.manage_workspace, delete=True, **identities)
        call(spaces.manage_workspace, delete=True, workspace_id=wid, user_id=member)
        assert call(spaces.list_workspaces, user_id=member) == []
        print("通过 5/5：知识库删除保留工单、空间改名、所有权原子转移、仅新所有者可删除。")
    finally:
        with Session(engine) as session, session.begin():
            ticket_ids = select(Ticket.id).where(Ticket.workspace_id == wid)
            session.execute(delete(TicketActivity).where(TicketActivity.ticket_id.in_(ticket_ids)))
            session.execute(delete(Ticket).where(Ticket.workspace_id == wid))
            session.execute(delete(AgentRun).where(AgentRun.workspace_id == wid))
            cids = select(Conversation.id).where(Conversation.workspace_id == wid)
            session.execute(delete(Message).where(Message.conversation_id.in_(cids)))
            session.execute(delete(Conversation).where(Conversation.workspace_id == wid))
            session.execute(delete(TicketDraft).where(TicketDraft.workspace_id == wid))
            session.execute(update(Document).where(Document.workspace_id == wid).values(active_version_id=None))
            session.execute(delete(Job).where(Job.workspace_id == wid))
            session.execute(delete(DocumentParentChunk).where(DocumentParentChunk.version_id == vid))
            session.execute(delete(DocumentVersion).where(DocumentVersion.document_id == docid))
            session.execute(delete(Document).where(Document.workspace_id == wid))
            session.execute(delete(Product).where(Product.workspace_id == wid))
            session.execute(delete(KnowledgeBase).where(KnowledgeBase.workspace_id == wid))
            session.execute(delete(Invitation).where(Invitation.workspace_id == wid))
            session.execute(delete(Membership).where(Membership.workspace_id == wid))
            session.execute(delete(Workspace).where(Workspace.id == wid))
            session.execute(delete(User).where(User.id.in_([owner, admin, member, outsider])))
        print("本次专属测试记录已清理；未发送邮件，未调用模型、MinerU 或 Milvus。")


if __name__ == "__main__":
    main()
