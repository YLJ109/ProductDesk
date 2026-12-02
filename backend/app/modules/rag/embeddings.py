"""创建百炼和 Ollama 向量模型客户端。"""

from langchain_openai import OpenAIEmbeddings

from app.core.config import get_settings

settings = get_settings()


def create_bailian_embeddings() -> OpenAIEmbeddings:
    """创建阿里云百炼向量客户端。"""

    return OpenAIEmbeddings(
        base_url=str(settings.embedding_api_base),  # 百炼接口地址
        api_key=settings.embedding_api_key,  # 百炼密钥
        model=settings.embedding_model,  # 向量模型名称
        dimensions=settings.embedding_dimensions,  # 向量维度
        chunk_size=settings.embedding_batch_size,  # 每批发送的文本数量
        timeout=settings.embedding_timeout_seconds,  # 请求超时秒数
        check_embedding_ctx_length=False,  # 直接发送文本
        model_kwargs={"encoding_format": "float"},  # 返回数字形式的向量
    )


def create_ollama_embeddings() -> OpenAIEmbeddings:
    """创建 Ollama 向量客户端，使用模型默认维度。"""

    return OpenAIEmbeddings(
        base_url=str(settings.ollama_api_base),  # Ollama 的 /v1 兼容接口地址
        api_key=settings.ollama_api_key,  # 本地服务的密钥占位值
        model=settings.ollama_embedding_model,  # 本地向量模型名称
        chunk_size=settings.embedding_batch_size,  # 每批发送的文本数量
        timeout=settings.ollama_timeout_seconds,  # 请求超时秒数
        check_embedding_ctx_length=False,  # 直接发送文本
        model_kwargs={"encoding_format": "float"},  # 返回数字形式的向量
    )
