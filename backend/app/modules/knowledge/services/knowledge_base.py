from uuid import UUID  # 空间编号、用户编号的类型

from sqlalchemy.orm import Session  # 数据库会话

from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError
from app.modules.knowledge.repositories import knowledge_base as knowledge_base_repository
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseCreate, KnowledgeBaseRead
from app.modules.workspaces.repositories.workspace import append_workspace_audit
from app.modules.workspaces.services.workspace import require_workspace_manager, require_workspace_member


def require_readable_knowledge_base(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID
) -> None:
    """检查成员及知识库可见范围，事务由调用方管理。"""
    membership = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)
    knowledge_base = knowledge_base_repository.get_knowledge_base(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id
    )
    if knowledge_base is None:
        raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")
    if knowledge_base.visibility == "managers" and membership.role not in ("owner", "admin"):
        raise KnowledgeBaseNotFoundError("知识库不存在或不可访问")


def create_knowledge_base(
    session: Session, data: KnowledgeBaseCreate, *, workspace_id: UUID, user_id: UUID
) -> KnowledgeBaseRead:
    with session.begin():
        require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)

        knowledge_base = knowledge_base_repository.create_knowledge_base(
            session, workspace_id=workspace_id, name=data.name, visibility=data.visibility
        )

        append_workspace_audit(
            session,
            workspace_id=workspace_id,
            actor_id=user_id,
            target_id=knowledge_base.id,
            action="knowledge_base.created",
            changes={"visibility": data.visibility},
        )
        result = KnowledgeBaseRead.model_validate(knowledge_base)

    return result


def list_knowledge_bases(session: Session, *, workspace_id: UUID, user_id: UUID) -> list[KnowledgeBaseRead]:
    membership = require_workspace_member(session, workspace_id=workspace_id, user_id=user_id)  # 有效成员即可查询
    include_managers_only = membership.role in ("owner", "admin")  # 所有者、管理员可查看内部资料

    knowledge_bases = knowledge_base_repository.list_knowledge_bases(
        session, workspace_id=workspace_id, include_managers_only=include_managers_only
    )

    return [KnowledgeBaseRead.model_validate(knowledge_base) for knowledge_base in knowledge_bases]
