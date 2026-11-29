"""创建 Milvus 向量库。"""

from langchain_core.embeddings import Embeddings
from langchain_milvus import Milvus

from app.core.config import get_settings


def create_vector_store(embeddings: Embeddings, collection_name: str) -> Milvus:
    """创建向量库客户端，附加信息使用动态字段保存。"""
    settings = get_settings()

    return Milvus(
        embedding_function=embeddings,  # 百炼或 Ollama 向量模型
        collection_name=collection_name,  # 集合名称，类似数据库的表名
        enable_dynamic_field=True,  # 允许每个片段携带不同的标题、页码等信息
        connection_args={
            "uri": str(settings.milvus_uri),
            "token": settings.milvus_token.get_secret_value(),
            "db_name": settings.milvus_database,
        },
    )