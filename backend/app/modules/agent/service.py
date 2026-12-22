"""官方 Agent 执行器；业务工具与消息持久化分别维护。"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import aclosing
from uuid import UUID

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware, after_model
from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from langchain.agents.middleware.tool_call_limit import ToolCallLimitExceededError
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from openai import APIError

from app.core.config import get_settings
from app.core.prompts import get_prompt
from app.modules.agent.exceptions import AgentError, AgentLimitError, AgentUnavailableError
from app.modules.agent.graph import create_business_graph
from app.modules.agent.schemas import AgentResponse, TicketDraft
from app.modules.agent.tools import create_knowledge_tools, create_product_tools, create_ticket_tools
from app.modules.knowledge.services.retrieval import SourceCollector
from app.modules.rag.answer import create_chat_model, model_runtime_scope
from app.modules.rag.grounding import render_agent_selection

SYSTEM_PROMPT = get_prompt("agent_system")


@after_model
def single_draft_call(state, runtime):
    """保存草稿必须单独执行，避免混合并行工具失败后遗留未展示的草稿。"""
    calls = state["messages"][-1].tool_calls
    if len(calls) > 1 and any(call["name"] == "prepare_ticket" for call in calls):
        raise AgentError("请先完成资料查询，再单独整理一份售后草稿")


def _messages(question: str, history: list[tuple[str, str]] | None = None) -> dict:
    question = question.strip()
    limit = get_settings().chat_input_max_chars
    if not 1 <= len(question) <= limit:
        raise ValueError(f"问题长度必须在 1～{limit} 个字符之间")
    messages = [
        {"role": "user" if role == "human" else "assistant", "content": text}
        for role, text in history or []
        if role in ("human", "ai")
    ]
    return {"messages": [*messages, {"role": "user", "content": question}]}


def _tool_events(messages) -> list[tuple[str, dict | list[dict]]]:
    """读取 artifact（结构化附加结果），不解析模型正文中的 JSON。"""
    events = []
    sources = None
    for message in messages:
        if not isinstance(message, ToolMessage) or not isinstance(message.artifact, dict):
            continue
        if "sources" in message.artifact:
            snapshot = message.artifact["sources"]
            if sources is None or len(snapshot) > len(sources):
                sources = snapshot
        if "draft" in message.artifact:
            draft = TicketDraft.model_validate(message.artifact["draft"])
            events.extend([("draft", draft.model_dump(mode="json")), ("delta", {"text": message.text})])
    return ([("sources", sources)] if sources is not None else []) + events


def run_agent(question: str, *, workspace_id: UUID, user_id: UUID, knowledge_base_id: UUID) -> AgentResponse:
    """普通接口收集同一事件流，不再运行旧的 Agent。"""

    async def collect() -> AgentResponse:
        texts = []
        draft = None

        async with aclosing(
            stream_agent(question, workspace_id=workspace_id, user_id=user_id, knowledge_base_id=knowledge_base_id)
        ) as events:
            async for name, payload in events:
                if name == "delta":
                    texts.append(payload["text"])
                elif name == "draft":
                    draft = TicketDraft.model_validate(payload)

        return AgentResponse(answer="".join(texts), draft=draft)

    return asyncio.run(collect())


async def _stream_agent(
    question: str,
    *,
    workspace_id: UUID,
    user_id: UUID,
    knowledge_base_id: UUID,
    history: list[tuple[str, str]] | None = None,
    product_id: UUID | None = None,
    execution_callback: BaseCallbackHandler | None = None,
    usage_callback: BaseCallbackHandler | None = None,
) -> AsyncIterator[tuple[str, dict | list[dict]]]:
    """将业务主图输出转换为现有文字、来源和草稿事件。"""
    values = _messages(question, history)
    agent = create_routed_agent(
        workspace_id=workspace_id,
        user_id=user_id,
        knowledge_base_id=knowledge_base_id,
        **({"product_id": product_id} if product_id else {}),
    )
    callbacks = [item for item in (execution_callback, usage_callback) if item is not None]
    has_text = False
    emitted_sources = []
    tool_labels = {
        "search_products": "正在查找产品",
        "get_product": "正在核对产品信息",
        "search_knowledge": "正在检索知识库",
        "prepare_ticket": "正在整理售后草稿",
    }
    last_progress = None
    try:
        async with aclosing(
            agent.astream(
                values,
                stream_mode=["messages", "updates"],
                subgraphs=True,
                **({"config": {"callbacks": callbacks}} if callbacks else {}),
            )
        ) as events:
            async for namespace, mode, payload in events:
                if mode == "messages":
                    message, metadata = payload
                    if execution_callback is not None:
                        progress = None
                        if isinstance(message, AIMessageChunk) and message.tool_call_chunks:
                            progress = tool_labels.get(message.tool_call_chunks[0].get("name"))
                        elif (
                            isinstance(message, ToolMessage)
                            and message.status != "error"
                            and message.name != "prepare_ticket"
                        ):
                            progress = "正在核对资料" if message.name == "search_knowledge" else "正在整理产品信息"
                        if progress and progress != last_progress:
                            last_progress = progress
                            yield "progress", {"text": progress}
                    if isinstance(message, ToolMessage) and isinstance(message.artifact, dict):
                        snapshot = message.artifact.get("sources", [])
                        if len(snapshot) > len(emitted_sources):
                            emitted_sources = snapshot
                            yield "sources", snapshot
                    node = metadata.get("langgraph_node")
                    if node not in ("model", "chitchat") or metadata.get("verified_excerpts"):
                        continue
                    if isinstance(message, (AIMessage, AIMessageChunk)) and message.text:
                        has_text = True
                        yield "delta", {"text": message.text}
                elif mode == "updates" and not namespace:
                    for update in payload.values():
                        if not isinstance(update, dict):
                            continue
                        messages = update.get("messages", [])
                        for name, data in _tool_events(messages):
                            if name == "sources" and data == emitted_sources:
                                continue
                            if name == "delta":
                                has_text = True
                            yield name, data
                        # 固定回复没有模型文字流，从节点结果补发一次。
                        if not has_text:
                            for message in reversed(messages):
                                if isinstance(message, AIMessage) and not message.tool_calls and message.text:
                                    has_text = True
                                    yield "delta", {"text": message.text}
                                    break
    except (ModelCallLimitExceededError, ToolCallLimitExceededError) as exc:
        raise AgentLimitError("模型或工具调用已达上限，请缩小问题范围") from exc
    except APIError as exc:
        raise AgentUnavailableError("模型服务暂时不可用，请稍后重试") from exc


async def stream_agent(
    question: str,
    *,
    workspace_id: UUID,
    user_id: UUID,
    knowledge_base_id: UUID,
    history: list[tuple[str, str]] | None = None,
    product_id: UUID | None = None,
    execution_callback: BaseCallbackHandler | None = None,
    usage_callback: BaseCallbackHandler | None = None,
) -> AsyncIterator[tuple[str, dict | list[dict]]]:
    """所有生成步骤共享截止时间，不因收到新片段而重新计时。"""
    async with model_runtime_scope():
        loop = asyncio.get_running_loop()
        deadline = loop.time() + get_settings().agent_generation_timeout_seconds

        async with aclosing(
            _stream_agent(
                question,
                workspace_id=workspace_id,
                user_id=user_id,
                knowledge_base_id=knowledge_base_id,
                history=history,
                product_id=product_id,
                **({"execution_callback": execution_callback} if execution_callback is not None else {}),
                **({"usage_callback": usage_callback} if usage_callback is not None else {}),
            )
        ) as events:
            while True:
                if loop.time() >= deadline:
                    raise AgentLimitError("本轮处理已超时，请缩小问题范围后重试")

                timer = asyncio.timeout_at(deadline)
                try:
                    async with timer:
                        event = await anext(events)
                except StopAsyncIteration:
                    if timer.expired() or loop.time() >= deadline:
                        raise AgentLimitError("本轮处理已超时，请缩小问题范围后重试") from None
                    return
                except TimeoutError as exc:
                    if not timer.expired():
                        raise
                    raise AgentLimitError("本轮处理已超时，请缩小问题范围后重试") from exc

                if timer.expired() or loop.time() >= deadline:
                    raise AgentLimitError("本轮处理已超时，请缩小问题范围后重试")

                yield event


def create_routed_agent(
    *, workspace_id: UUID, user_id: UUID, knowledge_base_id: UUID, checkpointer=None, product_id: UUID | None = None
):
    """每次执行绑定服务端身份，按业务分支创建所需工具。"""
    settings = get_settings()
    scope = dict(workspace_id=workspace_id, user_id=user_id, knowledge_base_id=knowledge_base_id)

    product_scope = {"scoped_product_id": product_id} if product_id else {}

    async def execute(state, tools, instruction: str, *, sources=None) -> dict:
        """复用官方工具循环，只把新增消息交回主图。"""
        remaining_model_calls = settings.agent_model_call_limit - 1
        if remaining_model_calls < 1:
            raise AgentLimitError("模型调用已达上限，请缩小问题范围")
        if sources is not None:
            instruction = get_prompt("agent_paragraph_selection")
        agent = create_agent(
            model=create_chat_model(),
            tools=tools,
            system_prompt=(instruction if sources is not None else f"{SYSTEM_PROMPT}\n{instruction}")
            + ("\n" + get_prompt("agent_product_scope") if product_id else ""),
            middleware=[
                single_draft_call,
                ModelCallLimitMiddleware(run_limit=remaining_model_calls, exit_behavior="error"),
                ToolCallLimitMiddleware(run_limit=settings.agent_tool_call_limit, exit_behavior="error"),
            ],
        )
        result = await agent.ainvoke(
            {"messages": state["messages"]}, config={"metadata": {"verified_excerpts": sources is not None}}
        )
        added = result["messages"][len(state["messages"]) :]
        for message in added:
            if isinstance(message, ToolMessage) and message.name == "prepare_ticket":
                if (
                    message.status == "error"
                    or not isinstance(message.artifact, dict)
                    or not message.artifact.get("draft")
                ):
                    raise AgentUnavailableError("草稿工具未返回保存凭证，请核对产品和故障信息后重试。")
        if sources is not None:
            for message in reversed(added):
                if isinstance(message, AIMessage) and not message.tool_calls:
                    message.content = render_agent_selection(message.text, sources.snapshot())
                    break
        return {"messages": added}

    async def product_node(state) -> dict:
        """产品咨询复用数据库查询工具，不开放草稿工具。"""
        tools = create_product_tools(workspace_id=workspace_id, user_id=user_id, **product_scope)
        return await execute(state, tools, get_prompt("agent_product"))

    async def knowledge_node(state) -> dict:
        """知识问答复用现有 RAG 工具与来源编号。"""
        sources = SourceCollector(settings.rag_context_max_chars)
        tools = create_knowledge_tools(**scope, sources=sources, select_paragraphs=True, **product_scope)
        return await execute(state, tools, get_prompt("agent_knowledge"), sources=sources)

    async def ticket_node(state) -> dict:
        """售后分支可查询产品与依据，只整理草稿。"""
        sources = SourceCollector(settings.rag_context_max_chars)
        tools = create_product_tools(workspace_id=workspace_id, user_id=user_id, **product_scope)
        tools += create_knowledge_tools(**scope, sources=sources, **product_scope)
        tools += create_ticket_tools(**scope, sources=sources, **product_scope)
        return await execute(state, tools, get_prompt("agent_ticket"))

    nodes = {"product": product_node, "knowledge": knowledge_node, "ticket": ticket_node}
    return create_business_graph(nodes, checkpointer=checkpointer)
