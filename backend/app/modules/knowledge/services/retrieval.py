"""知识库检索、来源整理和回答，独立于上传与预览。"""

from threading import Lock
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.knowledge.exceptions import DocumentNotFoundError
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.schemas.knowledge_base import (
    KnowledgeBaseAnswerResponse,
    KnowledgeBaseAnswerSource,
    KnowledgeBaseSearchHit,
)
from app.modules.knowledge.services.knowledge_base import require_readable_knowledge_base
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.repositories import product as product_repository
from app.modules.rag.answer import generate_answer
from app.modules.rag.vector_store import search_parent_ids


class SourceCollector:
    """一轮回答的来源编号与字符预算；工具并行时串行合并结果。"""

    def __init__(self, max_chars: int):
        self.max_chars = max_chars
        self._sources: dict[tuple[UUID, UUID], KnowledgeBaseAnswerSource] = {}
        self._lock = Lock()

    def collect(self, hits: list[KnowledgeBaseSearchHit]) -> list[KnowledgeBaseAnswerSource]:
        with self._lock:
            remaining = self.max_chars - sum(len(source.content) for source in self._sources.values())
            selected = {}
            for hit in hits:
                key = (hit.id, hit.version_id)
                if key not in self._sources:
                    if remaining <= 0 or not hit.content:
                        continue
                    source = KnowledgeBaseAnswerSource(
                        number=len(self._sources) + 1,
                        id=hit.id,
                        version_id=hit.version_id,
                        title=hit.title[:200],
                        content=hit.content[:remaining],
                    )
                    self._sources[key] = source
                    remaining -= len(source.content)
                selected[key] = self._sources[key]
            return list(selected.values())

    def snapshot(self) -> list[dict]:
        with self._lock:
            return [source.model_dump(mode="json") for source in self._sources.values()]


def format_sources(sources: list[KnowledgeBaseAnswerSource]) -> str:
    """普通问答、流式和工具共用相同的引用格式。"""
    return "\n\n".join(f"[{source.number}] {source.title}\n{source.content}" for source in sources)


def search_parent_chunks(
    session: Session,
    store=None,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    query: str,
    top_k: int,
    product_id: UUID | None = None,
) -> list[DocumentParentChunk]:
    """检索子片段，返回当前有权读取的父正文。"""
    query = query.strip()
    if not query:
        raise ValueError("问题不能为空")
    if not 1 <= top_k <= 100:
        raise ValueError("检索数量须为 1～100")

    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id
        )
        if (
            product_id is not None
            and product_repository.get_product_by_id(session, product_id, workspace_id=workspace_id) is None
        ):
            raise ProductNotFoundError("产品不存在或不可访问")
        product_scope = {"product_id": product_id} if product_id is not None else {}
        version_ids = document_repository.list_active_version_ids(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, **product_scope
        )
        parent_ids = document_repository.list_active_parent_ids(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, **product_scope
        )

    if not version_ids:
        return []

    parent_ids = search_parent_ids(
        store=store,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        version_ids=version_ids,
        query=query,
        top_k=top_k,
        parent_ids=parent_ids,
    )

    session.expire_all()  # 检索期间可能发生撤权或版本切换
    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id
        )
        parents = document_repository.get_parent_chunks(
            session,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            parent_ids=parent_ids,
            **product_scope,
        )

    return parents


def prepare_answer_sources(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    query: str,
    top_k: int,
    product_id: UUID | None = None,
) -> list[KnowledgeBaseAnswerSource]:
    """检索并限制参考正文长度。"""
    parents = search_parent_chunks(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=user_id,
        query=query,
        top_k=top_k,
        **({"product_id": product_id} if product_id else {}),
    )

    collector = SourceCollector(get_settings().rag_context_max_chars)
    return collector.collect([KnowledgeBaseSearchHit.model_validate(parent) for parent in parents])


def check_answer_sources(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    sources: list[KnowledgeBaseAnswerSource],
) -> None:
    """重新检查访问权限和参考版本。"""
    session.expire_all()
    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id
        )
        current = document_repository.get_parent_chunks(
            session,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            parent_ids=[source.id for source in sources],
        )
        if {(parent.id, parent.version_id) for parent in current} != {
            (source.id, source.version_id) for source in sources
        }:
            raise DocumentNotFoundError("参考文档已变化，请重新提问")


def answer_knowledge_base(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    query: str,
    top_k: int,
    product_id: UUID | None = None,
) -> KnowledgeBaseAnswerResponse:
    """普通问答接口，复用来源处理。"""
    sources = prepare_answer_sources(
        session,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=user_id,
        query=query,
        top_k=top_k,
        **({"product_id": product_id} if product_id else {}),
    )
    if not sources:
        return KnowledgeBaseAnswerResponse(answer="知识库中没有找到相关资料，暂时无法回答。", sources=[])

    context = format_sources(sources)
    answer = generate_answer(query, context)
    check_answer_sources(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, sources=sources
    )
    return KnowledgeBaseAnswerResponse(answer=answer, sources=sources)


def read_source_context(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID, parent_id: UUID, version_id: UUID
):
    """按当前权限重新定位有效引用，返回命中正文与相邻段落。"""
    with session.begin():
        require_readable_knowledge_base(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id
        )
        parents = document_repository.get_parent_chunks(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, parent_ids=[parent_id]
        )
        if not parents or parents[0].version_id != version_id:
            raise DocumentNotFoundError("引用版本已失效或不可访问")
        parent = parents[0]
        document = session.scalar(
            select(Document)
            .join(DocumentVersion, DocumentVersion.document_id == Document.id)
            .where(
                DocumentVersion.id == version_id,
                Document.workspace_id == workspace_id,
                Document.knowledge_base_id == knowledge_base_id,
                Document.deleted_at.is_(None),
                Document.active_version_id == version_id,
                DocumentVersion.status == "published",
            )
        )
        if document is None:
            raise DocumentNotFoundError("引用版本已失效或不可访问")
        neighbors = session.scalars(
            select(DocumentParentChunk)
            .where(
                DocumentParentChunk.version_id == version_id,
                DocumentParentChunk.parent_index.between(max(0, parent.parent_index - 1), parent.parent_index + 1),
            )
            .order_by(DocumentParentChunk.parent_index)
        ).all()
        return {
            "document_id": document.id,
            "filename": document.display_name or document.filename,
            "version_id": version_id,
            "parent_id": parent_id,
            "sections": [{"id": row.id, "title": row.title, "content": row.content} for row in neighbors],
        }
