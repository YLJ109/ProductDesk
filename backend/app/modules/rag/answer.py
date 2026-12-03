"""RAG 模型创建、回答生成和检索问题改写。"""

import logging
from asyncio import timeout
from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager, contextmanager
from contextvars import ContextVar

import httpx
from anyio import CancelScope
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import SystemMessage
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_openai import ChatOpenAI
from openai import APIError

from app.core.config import get_settings
from app.core.prompts import get_prompt
from app.modules.conversations.budget import ModelBudgetExceeded
from app.modules.platform.model_config import current_model, load_runtime_model
from app.modules.rag.grounding import render_grounded_answer

settings = get_settings()
logger = logging.getLogger(__name__)

EMPTY_ANSWER = "知识库中没有找到相关资料，暂时无法回答。"

SYSTEM_PROMPT = get_prompt("rag_answer_system") + "\n" + get_prompt("grounded_output_contract")

REWRITE_SYSTEM_PROMPT = get_prompt("rag_rewrite_system")

ANSWER_PROMPT = ChatPromptTemplate.from_messages(
    [
        SystemMessage(content=SYSTEM_PROMPT),
        MessagesPlaceholder("history", optional=True),
        ("human", get_prompt("rag_answer_user")),
    ]
)

REWRITE_PROMPT = ChatPromptTemplate.from_messages(
    [("system", REWRITE_SYSTEM_PROMPT), MessagesPlaceholder("history"), ("human", get_prompt("rag_rewrite_user"))]
)


def create_bailian_chat() -> ChatOpenAI:
    """创建百炼客户端，参数来自 Settings/.env。"""
    if settings.llm_api_base is None or not settings.llm_api_key.get_secret_value():
        raise ValueError("请配置百炼对话地址和密钥")

    return ChatOpenAI(
        base_url=str(settings.llm_api_base),
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        stream_usage=settings.llm_stream_usage,
        timeout=settings.llm_timeout_seconds,
        max_tokens=settings.llm_max_tokens,
        max_retries=0,
        **_http_clients(),
    )


def create_ollama_chat() -> ChatOpenAI:
    """通过 Ollama 的 OpenAI 兼容接口创建客户端。"""
    if not settings.ollama_model.strip():
        raise ValueError("请配置 Ollama 对话模型名称")

    return ChatOpenAI(
        base_url=str(settings.ollama_api_base),
        api_key=settings.ollama_api_key,
        model=settings.ollama_model,
        stream_usage=settings.ollama_stream_usage,
        timeout=settings.ollama_timeout_seconds,
        max_tokens=settings.llm_max_tokens,
        max_retries=0,
        **_http_clients(),
    )


_model_clients: ContextVar[list | None] = ContextVar("model_clients", default=None)


@asynccontextmanager
async def model_runtime_scope():
    """一轮共享快照，连接池只在当前事件循环使用并于结束时释放。"""
    if _model_clients.get() is not None:
        yield
        return
    clients = []
    scope_token = _model_clients.set(clients)
    model_token = current_model.set(current_model.get())
    try:
        yield
    finally:
        current_model.reset(model_token)
        _model_clients.reset(scope_token)
        with CancelScope(shield=True):
            for sync_client, async_client in clients:
                sync_client.close()
                await async_client.aclose()


@contextmanager
def sync_model_runtime_scope():
    """同步回答的客户端不跨请求复用；异步客户端未使用但仍显式关闭。"""
    import asyncio

    clients = []
    scope_token = _model_clients.set(clients)
    model_token = current_model.set(current_model.get())
    try:
        yield
    finally:
        current_model.reset(model_token)
        _model_clients.reset(scope_token)
        for sync_client, async_client in clients:
            sync_client.close()
            asyncio.run(async_client.aclose())


def _http_clients() -> dict:
    """模型连接不继承系统代理，客户端随当前轮次统一释放。"""
    sync_client = httpx.Client(follow_redirects=False, trust_env=False)
    async_client = httpx.AsyncClient(follow_redirects=False, trust_env=False)
    if _model_clients.get() is not None:
        _model_clients.get().append((sync_client, async_client))
    return {"http_client": sync_client, "http_async_client": async_client}


def create_chat_model() -> ChatOpenAI:
    """统一读取平台模型配置；对话中复用已经固定的快照。"""
    runtime = load_runtime_model()
    if _model_clients.get() is not None and current_model.get() is None:
        current_model.set(runtime)
    if runtime.source == "environment":
        if runtime.provider == "bailian":
            return create_bailian_chat()
        return create_ollama_chat()
    connection = runtime.connection
    return ChatOpenAI(
        base_url=connection.base_url,
        api_key=runtime.api_key.get_secret_value() or "ollama",
        model=connection.model,
        timeout=connection.timeout_seconds,
        max_tokens=connection.max_tokens,
        stream_usage=connection.stream_usage,
        max_retries=0,
        **_http_clients(),
    )


def generate_answer(question: str, context: str) -> str:
    """普通回答：传入问题和已经编号的参考资料。"""
    with sync_model_runtime_scope():
        if not context.strip():
            return EMPTY_ANSWER

        chain = ANSWER_PROMPT | create_chat_model() | StrOutputParser()
        return render_grounded_answer(chain.invoke({"question": question, "context": context}), context)


async def stream_answer(
    question: str,
    context: str,
    *,
    history: list[tuple[str, str]] | None = None,
    callbacks: list[BaseCallbackHandler] | None = None,
) -> AsyncIterator[str]:
    """流式回答，通过官方回调传递模型调用记录。"""
    async with model_runtime_scope():
        if not context.strip():
            yield EMPTY_ANSWER
            return

        chain = ANSWER_PROMPT | create_chat_model() | StrOutputParser()
        values = {"question": question, "context": context, "history": history or []}

        # 未传回调时保持原调用方式，兼容已有调用者。
        options = {"config": {"callbacks": callbacks}} if callbacks else {}
        collected = []
        async with aclosing(chain.astream(values, **options)) as chunks:
            async for text in chunks:
                if text:
                    collected.append(text)
        # 未校验的模型片段不能提前泄露；来源事件仍由上层先行发送。
        yield render_grounded_answer("".join(collected), context)


async def rewrite_question(
    question: str, history: list[tuple[str, str]], *, callbacks: list[BaseCallbackHandler] | None = None
) -> str:
    """改写检索问题，同时记录这次模型调用。"""
    async with model_runtime_scope():
        if not settings.rag_rewrite_enabled or not history:
            return question

        try:
            model = create_chat_model().bind(max_tokens=settings.rag_rewrite_max_tokens)
            chain = REWRITE_PROMPT | model | StrOutputParser()
            options = {"config": {"callbacks": callbacks}} if callbacks else {}

            async with timeout(settings.rag_rewrite_timeout_seconds):
                rewritten = await chain.ainvoke({"question": question, "history": history}, **options)

            rewritten = rewritten.strip()
            if 1 <= len(rewritten) <= settings.chat_input_max_chars:
                return rewritten

        except ModelBudgetExceeded:
            raise
        except (APIError, TimeoutError, ValueError):
            logger.warning("检索问题改写不可用，使用原问题")

        return question
