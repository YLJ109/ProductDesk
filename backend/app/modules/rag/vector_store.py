"""创建 Milvus 向量库。"""

import json
from hashlib import sha256
from uuid import UUID, uuid5

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_milvus import BM25BuiltInFunction, Milvus
from pymilvus import Function, FunctionType

from app.core.config import get_settings
from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings

RRF_RANKER = Function(
    name="rrf", input_field_names=[], function_type=FunctionType.RERANK, params={"reranker": "rrf", "k": 60}
)


def create_vector_store(embeddings: Embeddings, collection_name: str) -> Milvus:
    """创建向量库客户端，附加信息使用动态字段保存。"""
    settings = get_settings()

    return Milvus(
        embedding_function=embeddings,  # 百炼或 Ollama 向量模型
        builtin_function=BM25BuiltInFunction(analyzer_params={"type": "chinese"}),
        vector_field=["dense", "sparse"],
        collection_name=collection_name,  # 集合名称，类似数据库的表名
        enable_dynamic_field=True,  # 允许每个片段携带不同的标题、页码等信息
        consistency_level="Strong",
        connection_args={
            "uri": str(settings.milvus_uri),
            "token": settings.milvus_token.get_secret_value(),
            "db_name": settings.milvus_database,
        },
    )


def add_document_chunks(
    store: Milvus,
    chunks: list[Document],
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    document_id: UUID,
    version_id: UUID,
) -> list[str]:
    """补充片段来源，并写入向量库。"""
    settings = get_settings()

    for chunk in chunks:
        chunk.metadata.update(
            workspace_id=str(workspace_id),  # 空间编号
            knowledge_base_id=str(knowledge_base_id),  # 知识库编号
            document_id=str(document_id),  # 文档编号
            version_id=str(version_id),  # 版本编号
        )

    ids = [
        uuid5(version_id, json.dumps(chunk.model_dump(), sort_keys=True, ensure_ascii=False)).hex for chunk in chunks
    ]
    if store.col is None:
        store.add_documents(documents=chunks, ids=ids, timeout=settings.milvus_timeout_seconds)
    else:
        store.upsert(documents=chunks, ids=ids, timeout=settings.milvus_timeout_seconds)
    return ids


def search_document_chunks(
    store: Milvus,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    version_ids: list[UUID],
    query: str,
    top_k: int,
    parent_ids: list[UUID] | None = None,
) -> list[Document]:
    """在指定空间和知识库内混合检索，返回子片段。"""
    if not version_ids:
        return []

    version = json.dumps([str(version_id) for version_id in version_ids])

    scope = (
        f'workspace_id == "{workspace_id}" and knowledge_base_id == "{knowledge_base_id}" and version_id in {version}'
    )
    if parent_ids is not None:
        if not parent_ids:
            return []
        scope += " and parent_id in " + json.dumps([str(parent_id) for parent_id in parent_ids])
    settings = get_settings()
    ranker = (
        RRF_RANKER
        if settings.rag_rrf_k == 60
        else Function(
            name="rrf",
            input_field_names=[],
            function_type=FunctionType.RERANK,
            params={"reranker": "rrf", "k": settings.rag_rrf_k},
        )
    )
    return store.similarity_search(
        query, k=top_k, fetch_k=top_k, expr=scope, reranker=ranker, timeout=settings.milvus_timeout_seconds
    )


def create_index_store() -> Milvus:
    settings = get_settings()
    if settings.embedding_provider == "bailian":
        embeddings = create_bailian_embeddings()
        model = settings.embedding_model
        dimensions = settings.embedding_dimensions
        base_url = settings.embedding_api_base
    else:
        embeddings = create_ollama_embeddings()
        model = settings.ollama_embedding_model
        dimensions = settings.ollama_embedding_dimensions
        base_url = settings.ollama_api_base

    profile = f"{settings.embedding_provider}:{base_url}:{model}:{dimensions}"
    suffix = sha256(profile.encode()).hexdigest()[:16]
    collection_name = f"{settings.milvus_collection_prefix}_{suffix}"
    return create_vector_store(embeddings, collection_name)


def search_parent_ids(
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    version_ids: list[UUID],
    parent_ids: list[UUID] | None,
    query: str,
    top_k: int,
    store: Milvus | None = None,
) -> list[UUID]:
    """封装客户端生命周期与候选解析，只返回允许范围内的有序父编号。"""
    if not version_ids or parent_ids == []:
        return []
    owns_store = store is None
    if owns_store:
        store = create_index_store()
    try:
        children = search_document_chunks(
            store,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            version_ids=version_ids,
            parent_ids=parent_ids,
            query=query,
            top_k=min(500, top_k * max(3 if parent_ids is None else 1, get_settings().rag_fetch_multiplier)),
        )
        allowed = set(parent_ids) if parent_ids is not None else None
        selected = {}
        for child in children:
            try:
                parent_id = UUID(str(child.metadata.get("parent_id", "")))
            except (ValueError, TypeError, AttributeError):
                continue
            if allowed is None or parent_id in allowed:
                selected[parent_id] = None
        return list(selected)[: 500 if allowed is None else top_k]
    finally:
        if owns_store:
            store.client.close()
