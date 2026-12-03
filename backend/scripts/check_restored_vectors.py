"""在随机Milvus库重建恢复快照的全部父正文；只处理受限的本次演练。"""

import json
from time import perf_counter
from uuid import UUID, uuid4

from langchain_core.documents import Document
from pymilvus import MilvusClient

from app.core.config import get_settings
from app.modules.rag.chunker import split_parent_chunks
from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings
from app.modules.rag.vector_store import add_document_chunks, create_vector_store
from scripts.evaluate_after_sales import CachedEmbeddings


def check_vectors(records):
    """重建后逐父片段核对索引元数据；不把存在性检查当回答准确率。"""
    if not records or len(records) > 200 or sum(len(r["content"].encode()) for r in records) > 1024 * 1024:
        raise ValueError("向量演练仅允许1至200父片段、合计不超过1MiB正文")
    settings = get_settings()
    previous = settings.milvus_database
    database = "recovery_" + uuid4().hex
    client = MilvusClient(uri=str(settings.milvus_uri), token=settings.milvus_token.get_secret_value())
    store = None
    created = False
    started = perf_counter()
    report = {"parents": 0, "children": 0, "metadata_verified": False, "database": database}
    try:
        client.create_database(database)
        created = True
        settings.milvus_database = database
        embeddings = CachedEmbeddings(
            create_bailian_embeddings() if settings.embedding_provider == "bailian" else create_ollama_embeddings()
        )
        store = create_vector_store(embeddings, "restored_parents")
        workspace, knowledge_base = uuid4(), uuid4()
        for record in records:
            parent_id, version_id, document_id = (UUID(record[k]) for k in ("parent_id", "version_id", "document_id"))
            chunks = split_parent_chunks(
                [Document(page_content=record["content"], metadata={"parent_id": str(parent_id)})],
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
            add_document_chunks(
                store,
                chunks,
                workspace_id=workspace,
                knowledge_base_id=knowledge_base,
                document_id=document_id,
                version_id=version_id,
            )
            found = store.client.query(
                collection_name="restored_parents",
                filter="parent_id == " + json.dumps(str(parent_id)),
                output_fields=["parent_id", "version_id", "document_id"],
                limit=1000,
                consistency_level="Strong",
                timeout=settings.milvus_timeout_seconds,
            )
            assert len(found) == len(chunks) and all(
                row["version_id"] == str(version_id) and row["document_id"] == str(document_id) for row in found
            ), "恢复向量数量或来源元数据不一致"
            report["parents"] += 1
            report["children"] += len(chunks)
        report["metadata_verified"] = True
        report["elapsed_seconds"] = round(perf_counter() - started, 3)
        return report
    finally:
        settings.milvus_database = previous
        if store is not None:
            store.client.close()
        if created:
            client.use_database(database)
            for collection in client.list_collections():
                client.drop_collection(collection)
            client.use_database("default")
            client.drop_database(database)
            assert database not in client.list_databases(), "演练库未清理"
        client.close()
