"""验证向量生成、Milvus 写入和检索。"""

from uuid import uuid4

from langchain_core.documents import Document

from app.core.config import get_settings
from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings
from app.modules.rag.vector_store import create_vector_store


def main() -> None:
    settings = get_settings()

    if settings.embedding_provider == "bailian":
        embeddings = create_bailian_embeddings()
    else:
        embeddings = create_ollama_embeddings()

    # 每次使用独立测试集合，避免影响已有文档。
    collection_name = f"test_chunks_{uuid4().hex}"
    store = create_vector_store(embeddings, collection_name)
    documents = [
        Document(
            page_content="上传文档：进入知识库，点击上传文档，选择 PDF、TXT 或 Markdown 文件。",
            metadata={"workspace_id": "test_workspace", "knowledge_base_id": "test_kb"},
        ),
        Document(
            page_content="邀请成员：进入工作空间，点击邀请成员，填写对方的邮箱地址。",
            metadata={"workspace_id": "test_workspace", "knowledge_base_id": "test_kb"},
        ),
    ]

    try:
        # 库自动生成向量，并保存正文和附加信息。
        store.add_documents(documents=documents, ids=["upload", "invite"], timeout=settings.milvus_timeout_seconds)
        results = store.similarity_search(
            "怎么把 PDF 放进知识库？",
            k=1,
            timeout=settings.milvus_timeout_seconds,
            expr='workspace_id == "test_workspace" and knowledge_base_id == "test_kb"',
        )
        if not results:
            raise RuntimeError("写入后未检索到测试文档")
        for document in results:
            print("检索正文：", document.page_content)
            print("来源信息：", document.metadata)
    finally:
        # 只清理本次创建的测试集合。
        try:
            store.client.drop_collection(collection_name=collection_name)
        except Exception as exc:
            print(f"测试集合清理失败，请检查集合 {collection_name}：{exc}")


if __name__ == "__main__":
    main()
