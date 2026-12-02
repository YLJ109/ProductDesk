from uuid import UUID

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from starlette.concurrency import run_in_threadpool

from app.db.session import SessionLocal
from app.modules.agent.exceptions import AgentRunConflictError
from app.modules.agent.graph import create_approval_graph
from app.modules.agent.run_service import get_or_create_message_run, get_run, mark_waiting, resolve_approval
from app.modules.agent.schemas import AgentApprovalResult, AgentRunRead, AgentRunResume


async def prepare_approval(
    checkpointer: AsyncPostgresSaver,
    *,
    run_id: UUID,
    draft_id: UUID,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> AgentRunRead:
    """绑定真实草稿并保存暂停点，失败后可用相同参数重试。"""
    flow = create_approval_graph(checkpointer)
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )

    def bind() -> AgentRunRead:
        """同步数据库操作在独立线程和独立 Session 中执行。"""
        with SessionLocal() as session:
            return mark_waiting(session, run_id=run_id, draft_id=draft_id, **scope)

    record = await run_in_threadpool(bind)
    config = {"configurable": {"thread_id": str(record.id)}}
    snapshot = await flow.aget_state(config)
    values = {"draft_id": str(record.ticket_draft_id), "draft_version": record.draft_version}
    if snapshot.values:
        same_draft = str(snapshot.values.get("draft_id")) == values["draft_id"]
        same_version = snapshot.values.get("draft_version") == values["draft_version"]
        if not same_draft or not same_version or snapshot.values.get("decision") is not None:
            raise AgentRunConflictError("检查点与当前待确认草稿不一致")
        if snapshot.next != ("approval",):
            raise AgentRunConflictError("当前检查点不处于待确认流程")
    if not any(task.interrupts for task in snapshot.tasks):
        # SQL 绑定与检查点分开提交；若中途失败，重试可以补齐暂停点。
        result = await flow.ainvoke(None if snapshot.values else values, config)
        if not result.get("__interrupt__"):
            raise AgentRunConflictError("确认流程未进入暂停状态")
    return await run_in_threadpool(bind)


async def resume_approval(
    checkpointer: AsyncPostgresSaver,
    data: AgentRunResume,
    *,
    run_id: UUID,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> AgentApprovalResult:
    """先提交幂等业务决定，再同步官方检查点；失败后可重试。"""
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )

    def load() -> AgentRunRead:
        """读取前重新检查当前身份与会话权限。"""
        with SessionLocal() as session:
            return get_run(session, run_id=run_id, **scope)

    def resolve() -> AgentApprovalResult:
        """正式业务操作使用独立 Session 和同一个短事务。"""
        with SessionLocal() as session:
            return resolve_approval(session, data, run_id=run_id, **scope)

    record = await run_in_threadpool(load)
    flow = create_approval_graph(checkpointer)
    config = {"configurable": {"thread_id": str(record.id)}}
    snapshot = await flow.aget_state(config)
    same_draft = str(snapshot.values.get("draft_id")) == str(record.ticket_draft_id)
    same_version = snapshot.values.get("draft_version") == record.draft_version == data.draft_version
    if not same_draft or not same_version:
        raise AgentRunConflictError("检查点与执行绑定不一致，请刷新")
    decision = snapshot.values.get("decision")
    if decision is not None and decision != data.decision:
        raise AgentRunConflictError("当前流程已经记录了其他决定")
    if decision is None and not any(task.interrupts for task in snapshot.tasks):
        raise AgentRunConflictError("当前流程没有等待确认的暂停点")
    if decision is not None and snapshot.next:
        raise AgentRunConflictError("当前检查点状态不一致")
    result = await run_in_threadpool(resolve)
    if decision is None:
        await flow.ainvoke(Command(resume=data.model_dump(mode="json")), config)
    return result


async def prepare_message_approval(
    checkpointer: AsyncPostgresSaver,
    *,
    request_id: UUID,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> AgentRunRead:
    """从已保存的消息取得草稿，准备或找回同一审批执行。"""
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )

    def load() -> AgentRunRead:
        """在短事务中查询消息并复用同请求的执行。"""
        with SessionLocal() as session:
            return get_or_create_message_run(session, request_id=request_id, **scope)

    record = await run_in_threadpool(load)
    if record.status in ("completed", "cancelled"):
        return record
    if record.status not in ("running", "waiting"):
        raise AgentRunConflictError("当前执行状态不能准备确认")
    return await prepare_approval(checkpointer, run_id=record.id, draft_id=record.ticket_draft_id, **scope)
