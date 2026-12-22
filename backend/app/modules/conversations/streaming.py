import json
import logging
from collections.abc import AsyncIterator
from contextlib import aclosing
from time import perf_counter
from uuid import UUID

from anyio import CancelScope
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.modules.agent.approval import prepare_message_approval
from app.modules.agent.exceptions import AgentError, AgentUnavailableError
from app.modules.agent.exceptions import AgentLimitError as AgentLimitError
from app.modules.agent.service import stream_agent
from app.modules.conversations import service as conversation_service
from app.modules.conversations.budget import CallBudget, ModelBudgetExceeded
from app.modules.conversations.exceptions import ConversationConflictError
from app.modules.conversations.execution import ExecutionRecorder
from app.modules.conversations.schemas import MessageCreate
from app.modules.conversations.usage import ModelUsageRecorder
from app.modules.knowledge.exceptions import DocumentNotFoundError
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseAnswerSource
from app.modules.knowledge.services import retrieval as retrieval_service
from app.modules.platform.model_config import current_model, load_runtime_model
from app.modules.rag.answer import rewrite_question, stream_answer

logger = logging.getLogger(__name__)


def sse_event(event: str, data: object) -> str:
    """编码一条 SSE 事件。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def stream_turn(
    data: MessageCreate,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    checkpointer: AsyncPostgresSaver | None = None,
) -> AsyncIterator[str]:
    """统一处理知识库问答和智能助手的保存、生成与收尾。"""
    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)
    turn_scope = dict(**scope, conversation_id=conversation_id)

    def load_model():
        with SessionLocal() as session:
            return load_runtime_model(session)

    def start():
        with SessionLocal() as session:
            return conversation_service.start_turn(session, data, **turn_scope)

    def load_history(before_position: int):
        settings = get_settings()

        with SessionLocal() as session:
            return conversation_service.prepare_history(
                session,
                **turn_scope,
                before_position=before_position,
                max_rounds=settings.chat_history_max_rounds,
                max_chars=settings.chat_history_max_chars,
            )

    def load_sources(query: str):
        with SessionLocal() as session:
            return retrieval_service.prepare_answer_sources(session, **scope, query=query, top_k=5, **product_scope)

    def check_sources(sources):
        # sources 为空时，现有函数仍会重新检查知识库访问权限。
        with SessionLocal() as session:
            retrieval_service.check_answer_sources(session, **scope, sources=sources)

    def finish(content, status, draft_id):
        with SessionLocal() as session:
            return conversation_service.finish_turn(
                session,
                **turn_scope,
                request_id=data.request_id,
                content=content,
                status=status,
                ticket_draft_id=draft_id,
                sources=sources if content else [],
                execution_trace=recorder.finish(status),
                model_usage=usage.finish() if usage is not None else [],
            )

    recorder = ExecutionRecorder()
    started_at = perf_counter()
    first_text_ms = None
    usage = None  # 加载实际模型成功后再创建，失败前没有模型调用。
    last_step_count = 0
    next_access_check = 0.0
    product_scope = {}
    turn = None
    parts = []
    sources = []
    draft_id = None
    pending_events = []  # 知识问答和草稿需完整校验后再发送。
    validated = False
    model_token = None
    final_status = "stopped"
    error_message = None

    try:
        # 开始与收尾都使用短暂取消保护，不在模型生成期间持有事务。
        with CancelScope(shield=True):
            turn = await run_in_threadpool(start)

        if not turn.created:
            yield sse_event("existing", turn.model_dump(mode="json"))
            return

        runtime = await run_in_threadpool(load_model)
        model_token = current_model.set(runtime)
        settings = get_settings()
        budget = CallBudget(
            settings.model_turn_budget_units,
            prices=settings.model_token_prices.get(f"{runtime.provider}/{runtime.connection.model}"),
            max_cost=settings.model_turn_max_cost,
        )
        usage = ModelUsageRecorder(
            runtime.provider, runtime.connection.model, budget=budget, max_output_tokens=runtime.connection.max_tokens
        )
        yield sse_event("started", turn.model_dump(mode="json"))
        product_scope = {"product_id": turn.product_id} if turn.product_id else {}
        history = await run_in_threadpool(load_history, turn.user_message.position)

        if turn.mode == "knowledge":
            with recorder.step("rewrite"):
                retrieval_query = await rewrite_question(data.content, history, callbacks=[usage])
            with recorder.step("retrieval"):
                sources = await run_in_threadpool(load_sources, retrieval_query)
            yield sse_event("execution", recorder.snapshot().model_dump(mode="json"))
            pending_events.append(("sources", [source.model_dump(mode="json") for source in sources]))

            context = retrieval_service.format_sources(sources)

            with recorder.step("model"):
                async with aclosing(stream_answer(data.content, context, history=history, callbacks=[usage])) as chunks:
                    async for text in chunks:
                        parts.append(text)
                        pending_events.append(("delta", {"text": text}))

        elif turn.mode == "agent":
            async with aclosing(
                stream_agent(
                    data.content,
                    **scope,
                    history=history,
                    execution_callback=recorder,
                    usage_callback=usage,
                    **product_scope,
                )
            ) as chunks:
                async for name, payload in chunks:
                    trace = recorder.snapshot()
                    if len(trace.steps) != last_step_count:
                        last_step_count = len(trace.steps)
                        yield sse_event("execution", trace.model_dump(mode="json"))
                    if name == "progress":
                        yield sse_event(name, payload)
                    elif name == "sources":
                        sources = [KnowledgeBaseAnswerSource.model_validate(value) for value in payload]
                        await run_in_threadpool(check_sources, sources)
                        yield sse_event(name, payload)
                    elif name == "draft":
                        draft_id = UUID(payload["id"])
                        pending_events.append((name, payload))
                    elif name == "delta":
                        parts.append(payload["text"])
                        if draft_id is not None:
                            pending_events.append((name, payload))
                            continue
                        if not payload["text"]:
                            continue
                        if perf_counter() >= next_access_check:
                            await run_in_threadpool(check_sources, sources)
                            next_access_check = perf_counter() + 0.5
                        if first_text_ms is None:
                            first_text_ms = round((perf_counter() - started_at) * 1000)
                        yield sse_event(name, payload)
                if draft_id is None and any(
                    step.kind == "tool" and step.status == "failed" for step in recorder.snapshot().steps
                ):
                    raise AgentUnavailableError("工具执行失败，未生成有效结果，请核对信息后重试。")

        else:
            raise ConversationConflictError("不支持的对话模式")

        try:
            with recorder.step("validation"):
                await run_in_threadpool(check_sources, sources)
        except Exception:
            # 权限或资料失效时，不保留本次回答及其草稿关联。
            parts.clear()
            sources.clear()
            draft_id = None
            raise

        validated = True
        # 草稿与知识问答在结束前统一复核。
        for name, payload in pending_events:
            if name == "delta" and payload["text"] and first_text_ms is None:
                first_text_ms = round((perf_counter() - started_at) * 1000)
            yield sse_event(name, payload)
        final_status = "completed"

    except DocumentNotFoundError:
        final_status = "failed"
        error_message = "参考资料已失效或无法访问，请重新检索后再试。"
        logger.warning("conversation evidence unavailable conversation_id=%s", conversation_id)
    except (AgentError, ModelBudgetExceeded) as exc:
        final_status = "failed"
        error_message = str(exc)
        logger.warning(
            "conversation generation interrupted conversation_id=%s reason=%s", conversation_id, type(exc).__name__
        )

    except Exception:
        final_status = "failed"
        error_message = "回答未完成或资料已变化，请刷新对话后重试。"
        logger.exception("conversation stream failed conversation_id=%s", conversation_id)

    finally:
        if not validated:
            parts.clear()
            sources.clear()
            draft_id = None
        if turn is not None and turn.created:
            try:
                with CancelScope(shield=True):
                    saved = await run_in_threadpool(finish, "".join(parts), final_status, draft_id)

                if not saved:
                    error_message = "消息状态已变化，请刷新对话。"

            except Exception:
                error_message = "回答保存失败，请刷新对话确认状态。"
                logger.exception("conversation finish failed conversation_id=%s", conversation_id)

        if model_token is not None:
            current_model.reset(model_token)
        logger.info(
            "conversation turn request_id=%s conversation_id=%s status=%s first_text_ms=%s total_ms=%s",
            data.request_id,
            conversation_id,
            final_status,
            first_text_ms,
            round((perf_counter() - started_at) * 1000),
        )

    if turn is not None and turn.created:
        yield sse_event("execution", recorder.finish(final_status).model_dump(mode="json"))

    if error_message:
        yield sse_event("error", {"message": error_message})
        return
    if turn.mode == "agent" and final_status == "completed" and draft_id is not None and checkpointer is not None:
        try:
            record = await prepare_message_approval(checkpointer, request_id=data.request_id, **turn_scope)
            yield sse_event("approval", record.model_dump(mode="json"))
        except Exception:
            logger.exception("approval preparation failed conversation_id=%s", conversation_id)
            yield sse_event("approval_error", {"message": "草稿已保存，审批准备失败，可刷新后重试。"})
    yield sse_event("done", {"request_id": str(data.request_id)})
