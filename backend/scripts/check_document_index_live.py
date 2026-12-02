"""验证 Markdown 切片、来源信息和 Milvus 入库检索。"""

import argparse
from pathlib import Path
from uuid import uuid4

from pymilvus import Function, FunctionType

from app.core.config import get_settings
from app.modules.rag.chunker import split_document
from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings
from app.modules.rag.parser import parse_text


def main() -> None:
    from app.modules.rag.vector_store import add_document_chunks, create_vector_store

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, help="可选：本地 Markdown 或 TXT 文件")
    parser.add_argument("--hybrid", action="store_true", help="额外验证 BM25 和混合检索")
    args = parser.parse_args()
    settings = get_settings()

    if args.path:
        if args.path.suffix.lower() not in {".md", ".txt"}:
            parser.error("本次只接收 Markdown 或 TXT；PDF 使用已解析的 Markdown 正文")
        content = args.path.read_bytes()
        content_format = "markdown" if args.path.suffix.lower() == ".md" else "text"
    else:
        content = (
            "# 文档管理\n\n## 上传\n进入知识库，点击上传文档，选择 PDF 文件。\n\n## 重试\n解析失败后点击重试。".encode()
        )
        content_format = "markdown"

    parsed = parse_text(content)
    chunks = split_document(
        parsed, content_format=content_format, chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap
    )
    if settings.embedding_provider == "bailian":
        embeddings = create_bailian_embeddings()
    else:
        embeddings = create_ollama_embeddings()

    collection_name = f"test_document_{uuid4().hex}"
    store = create_vector_store(embeddings, collection_name)
    workspace_id, knowledge_base_id, document_id, version_id = [uuid4() for _ in range(4)]

    try:
        ids = add_document_chunks(
            store,
            chunks,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            document_id=document_id,
            version_id=version_id,
        )
        assert len(ids) == len(chunks), "写入片段数量不匹配"
        scope = f'workspace_id == "{workspace_id}" and knowledge_base_id == "{knowledge_base_id}"'
        search_options = {}
        if args.hybrid:
            # 单查稀疏字段，避免仅向量检索成功却误判 BM25 已生效。
            sparse_results = store.client.search(
                collection_name=collection_name,
                data=[chunks[0].page_content],
                anns_field="sparse",
                filter=scope,
                limit=1,
                search_params={"metric_type": "BM25"},
                output_fields=["text"],
                consistency_level="Strong",
                timeout=settings.milvus_timeout_seconds,
            )
            assert sparse_results and sparse_results[0], "BM25 未召回测试正文"
            print("通过：BM25 单独召回正文")
            search_options["reranker"] = Function(
                name="rrf", input_field_names=[], function_type=FunctionType.RERANK, params={"reranker": "rrf", "k": 60}
            )
        results = store.similarity_search(
            chunks[0].page_content, k=1, expr=scope, timeout=settings.milvus_timeout_seconds, **search_options
        )
        assert results, "未检索到刚写入的片段"
        metadata = results[0].metadata
        for field, expected in {
            "workspace_id": workspace_id,
            "knowledge_base_id": knowledge_base_id,
            "document_id": document_id,
            "version_id": version_id,
        }.items():
            assert metadata[field] == str(expected), f"来源字段不匹配：{field}"
        assert "chunk_index" in metadata, "片段编号丢失"
        outsiders = store.similarity_search(
            chunks[0].page_content,
            k=1,
            expr=f'workspace_id == "{uuid4()}"',
            timeout=settings.milvus_timeout_seconds,
            **search_options,
        )
        assert not outsiders, "其他空间不应检索到这些片段"
        print(f"通过：切片并写入 {len(ids)} 条，来源字段正确，跨空间过滤有效")
        print("检索正文：", results[0].page_content)
        print("来源信息：", metadata)
    finally:
        try:
            store.client.drop_collection(collection_name=collection_name)
        except Exception as exc:
            print(f"测试集合清理失败，请检查集合 {collection_name}：{exc}")


if __name__ == "__main__":
    main()
