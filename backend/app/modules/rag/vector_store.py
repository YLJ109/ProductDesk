"""创建 Milvus 向量库。"""

from uuid import UUID, uuid4

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_milvus import BM25BuiltInFunction, Milvus
from pymilvus import Function, FunctionType

from app.core.config import get_settings
from hashlib import sha256

from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings
import json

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

    ids = [uuid4().hex for _ in chunks]
    return store.add_documents(documents=chunks, ids=ids, timeout=settings.milvus_timeout_seconds)


def search_document_chunks(
    store: Milvus, *, workspace_id: UUID, knowledge_base_id: UUID, version_ids:list[UUID],query: str, top_k: int
) -> list[Document]:
    """在指定空间和知识库内混合检索，返回子片段。"""
    if not version_ids:
        return []

    version = json.dumps([str(version_id) for version_id in version_ids])

    scope = f'workspace_id == "{workspace_id}" and knowledge_base_id == "{knowledge_base_id}" and version_id in {version}'
    return store.similarity_search(
        query, k=top_k, fetch_k=top_k, expr=scope, reranker=RRF_RANKER, timeout=get_settings().milvus_timeout_seconds
    )

def create_index_store()->Milvus:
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
    return create_vector_store(embeddings,collection_name)
