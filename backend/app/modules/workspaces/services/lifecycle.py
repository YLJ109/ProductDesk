"""对象逻辑删除：数据库状态先失效，原文件保留供追溯。"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modules.agent.models import AgentRun
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.tickets.models.ticket_draft import TicketDraft


def retire_scope(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID | None = None, document_id: UUID | None = None
) -> None:
    """在调用方事务中失效子资源；不删除正式售后单。"""
    now = datetime.now(UTC)
    documents = select(Document.id).where(Document.workspace_id == workspace_id)
    if knowledge_base_id:
        documents = documents.where(Document.knowledge_base_id == knowledge_base_id)
    if document_id:
        documents = documents.where(Document.id == document_id)
    versions = select(DocumentVersion.id).where(DocumentVersion.document_id.in_(documents))
    # Worker 先锁作业再发布文档；管理删除遵循相同顺序。
    session.execute(
        update(Job)
        .where(Job.document_version_id.in_(versions), Job.status.in_(("queued", "running")))
        .values(status="failed", error_code="resource_deleted", updated_at=now)
    )
    session.execute(
        update(Document)
        .where(Document.id.in_(documents), Document.deleted_at.is_(None))
        .values(deleted_at=now, active_version_id=None, updated_at=now)
    )
    if document_id:
        return
    query = select(Conversation).where(Conversation.workspace_id == workspace_id, Conversation.deleted_at.is_(None))
    if knowledge_base_id:
        query = query.where(Conversation.knowledge_base_id == knowledge_base_id)
    records = session.scalars(query.order_by(Conversation.id).with_for_update()).all()
    for record in records:
        record.deleted_at = now
        session.execute(
            update(Message)
            .where(Message.conversation_id == record.id, Message.status == "generating")
            .values(status="stopped", updated_at=now)
        )
        runs = session.scalars(select(AgentRun).where(AgentRun.conversation_id == record.id).with_for_update()).all()
        for run in runs:
            if run.status in ("pending", "running", "waiting"):
                run.status, run.updated_at = "cancelled", now
    drafts = update(TicketDraft).where(TicketDraft.workspace_id == workspace_id, TicketDraft.status == "pending")
    if knowledge_base_id:
        drafts = drafts.where(TicketDraft.knowledge_base_id == knowledge_base_id)
    session.execute(drafts.values(status="cancelled"))
