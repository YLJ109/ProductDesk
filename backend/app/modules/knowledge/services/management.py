"""知识库与文档展示信息、逻辑删除管理。"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.knowledge.exceptions import DocumentNotFoundError, KnowledgeBaseNotFoundError
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.schemas.document import DocumentRead
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseRead
from app.modules.workspaces.repositories.workspace import append_workspace_audit
from app.modules.workspaces.services.lifecycle import retire_scope
from app.modules.workspaces.services.workspace import lock_active_workspace, require_workspace_manager


def manage_resource(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    document_id: UUID | None = None,
    name: str | None = None,
    delete: bool = False,
):
    """管理员改名/删除；原始文件名和存储键不变。"""
    with session.begin():
        lock_active_workspace(session, workspace_id=workspace_id)
        require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
        base = session.scalar(
            select(KnowledgeBase)
            .where(
                KnowledgeBase.id == knowledge_base_id,
                KnowledgeBase.workspace_id == workspace_id,
                KnowledgeBase.deleted_at.is_(None),
            )
            .with_for_update()
        )
        if base is None:
            raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")
        if document_id:
            # 不先锁文档，删除时遵循作业→文档的既有顺序。
            record = session.scalar(
                select(Document).where(
                    Document.id == document_id,
                    Document.workspace_id == workspace_id,
                    Document.knowledge_base_id == knowledge_base_id,
                    Document.deleted_at.is_(None),
                )
            )
            if record is None:
                raise DocumentNotFoundError("文档不存在或不可访问")
            changed = delete or record.display_name != name
            if delete:
                retire_scope(
                    session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, document_id=document_id
                )
                session.refresh(record)
            else:
                record.display_name = name
            schema = DocumentRead
        else:
            record, schema = base, KnowledgeBaseRead
            changed = delete or base.name != name
            if delete:
                retire_scope(session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id)
                base.deleted_at = datetime.now(UTC)
            else:
                base.name = name
        if changed:
            resource = "document" if document_id else "knowledge_base"
            action = "deleted" if delete else "renamed"
            append_workspace_audit(
                session,
                workspace_id=workspace_id,
                actor_id=user_id,
                target_id=record.id,
                action=f"{resource}.{action}",
                changes={},
            )
        session.flush()
        result = schema.model_validate(record)
    return result
