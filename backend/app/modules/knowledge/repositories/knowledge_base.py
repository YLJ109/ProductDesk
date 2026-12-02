from uuid import UUID  # 工作空间编号的类型

from sqlalchemy import select  # 构造查询语句
from sqlalchemy.orm import Session  # 数据库会话

from app.modules.knowledge.models.knowledge_base import KnowledgeBase  # 知识库数据库模型
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseVisibility  # 可见范围类型


def create_knowledge_base(
    session: Session, *, workspace_id: UUID, name: str, visibility: KnowledgeBaseVisibility
) -> KnowledgeBase:

    knowledge_base = KnowledgeBase(workspace_id=workspace_id, name=name, visibility=visibility)
    session.add(knowledge_base)
    session.flush()

    return knowledge_base


def list_knowledge_bases(
    session: Session, *, workspace_id: UUID, include_managers_only: bool = False
) -> list[KnowledgeBase]:
    """按工作空间和可见范围查询知识库。"""

    statement = select(KnowledgeBase).where(
        KnowledgeBase.workspace_id == workspace_id, KnowledgeBase.deleted_at.is_(None)
    )

    if not include_managers_only:
        statement = statement.where(KnowledgeBase.visibility == "workspace")

    statement = statement.order_by(KnowledgeBase.created_at.desc(), KnowledgeBase.id.asc())

    return list(session.scalars(statement).all())


def get_knowledge_base(session: Session, *, workspace_id: UUID, knowledge_base_id: UUID) -> KnowledgeBase | None:
    """查询指定工作空间内的知识库。"""

    statement = select(KnowledgeBase).where(
        KnowledgeBase.workspace_id == workspace_id,  # 必须属于当前空间
        KnowledgeBase.id == knowledge_base_id,
        KnowledgeBase.deleted_at.is_(None),  # 必须是指定的知识库
    )

    return session.scalar(statement)  # 找到返回对象，找不到返回 None
