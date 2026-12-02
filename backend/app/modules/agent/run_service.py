from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.agent import repository
from app.modules.agent.exceptions import AgentRunConflictError, AgentRunNotFoundError
from app.modules.agent.models import AgentRun
from app.modules.agent.schemas import AgentApprovalResult, AgentRunCreate, AgentRunRead, AgentRunResume
from app.modules.conversations import repository as conversation_repository
from app.modules.conversations.exceptions import ConversationNotFoundError
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.knowledge.services.knowledge_base import require_readable_knowledge_base
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.tickets.schemas import TicketDraftAction
from app.modules.tickets.services.confirmation import cancel_ticket_draft, confirm_ticket_draft

GRAPH_VERSION = 1


def _expire_active_run(session: Session, **scope) -> bool:
    """调用方先锁会话；只收尾已过期的活动执行。"""
    record = repository.get_active_run(session, **scope)
    now = datetime.now(UTC)
    if record is None or record.expires_at is None or record.expires_at > now:
        return False

    record.status = "expired"
    record.error_code = "execution_expired"
    record.updated_at = now
    session.flush()
    return True


def _require_conversation(session: Session, *, for_update: bool = False, **scope) -> None:
    identity = {key: scope[key] for key in {"workspace_id", "knowledge_base_id", "user_id"}}
    require_readable_knowledge_base(session, **identity)
    conversation = conversation_repository.get_conversation(session, **scope, for_update=for_update)

    if conversation is None:
        raise ConversationNotFoundError("对话不存在或不可访问")
    if conversation.mode != "agent":
        raise AgentRunConflictError("只有智能助手对话可以创建执行记录")


def create_run(
    session: Session,
    data: AgentRunCreate,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> AgentRunRead:
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )

    with session.begin():
        _require_conversation(session, **scope, for_update=True)
        existing = repository.get_request_run(session, request_id=data.request_id, **scope)
        _expire_active_run(session, **scope)
        if existing is not None:
            return AgentRunRead.model_validate(existing)
        if repository.get_active_run(session, **scope) is not None:
            raise AgentRunConflictError("当前对话还未结束的执行,请先处理或取消")
        record = AgentRun(
            conversation_id=conversation_id,
            request_id=data.request_id,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            created_by=user_id,
            graph_version=GRAPH_VERSION,
            expires_at=datetime.now(UTC) + timedelta(seconds=get_settings().agent_run_timeout_seconds),
        )
        session.add(record)
        session.flush()
        result = AgentRunRead.model_validate(record)
    return result


def get_run(
    session: Session, *, run_id: UUID, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID, conversation_id: UUID
) -> AgentRunRead:
    """读取执行时重新验证权限，执行编号不能代替身份认证。"""
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )
    with session.begin():
        _require_conversation(session, **scope)
        record = repository.get_run(session, run_id=run_id, **scope)
        if record is None:
            raise AgentRunNotFoundError("执行不存在或不可访问")
        result = AgentRunRead.model_validate(record)
    return result


def claim_run(
    session: Session, *, run_id: UUID, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID, conversation_id: UUID
) -> AgentRunRead:
    """只有 pending 可以领取，重复领取不能再次启动执行。"""
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )
    with session.begin():
        # 修改时统一先锁会话、再锁执行，事务内不调用模型。
        _require_conversation(session, **scope, for_update=True)
        record = repository.get_run(session, run_id=run_id, for_update=True, **scope)
        if record is None:
            raise AgentRunNotFoundError("执行不存在或不可访问")
        if record.graph_version != GRAPH_VERSION:
            raise AgentRunConflictError("执行版本不兼容，不能使用当前工作流")
        if record.status != "pending":
            raise AgentRunConflictError("当前执行不是待执行状态，不能重复领取")
        if record.expires_at is not None and record.expires_at <= datetime.now(UTC):
            raise AgentRunConflictError("执行已过期，不能领取")
        record.status = "running"
        record.updated_at = datetime.now(UTC)
        session.flush()
        result = AgentRunRead.model_validate(record)
    return result


def mark_waiting(
    session: Session,
    *,
    run_id: UUID,
    draft_id: UUID,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> AgentRunRead:
    """固定草稿与版本；相同绑定允许重试，不允许换草稿。"""
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )
    with session.begin():
        _require_conversation(session, **scope, for_update=True)
        record = repository.get_run(session, run_id=run_id, for_update=True, **scope)
        if record is None:
            raise AgentRunNotFoundError("执行不存在或不可访问")
        if record.graph_version != GRAPH_VERSION or record.status not in ("running", "waiting"):
            raise AgentRunConflictError("当前执行版本或状态不允许等待确认")
        if record.status == "waiting" and record.ticket_draft_id != draft_id:
            raise AgentRunConflictError("执行已经绑定其他草稿")
        statement = select(TicketDraft).where(
            TicketDraft.id == draft_id,
            TicketDraft.workspace_id == workspace_id,
            TicketDraft.knowledge_base_id == knowledge_base_id,
            TicketDraft.created_by == user_id,
        )
        draft = session.scalar(statement.with_for_update().execution_options(populate_existing=True))
        now = datetime.now(UTC)
        if record.expires_at is not None and record.expires_at <= now:
            raise AgentRunConflictError("执行已过期")
        if draft is None or draft.status != "pending" or draft.expires_at <= now:
            raise AgentRunConflictError("草稿不存在、不可访问或已失效")
        if record.status == "waiting":
            if record.draft_version != draft.version:
                raise AgentRunConflictError("等待中的草稿版本已变化")
            return AgentRunRead.model_validate(record)
        record.ticket_draft_id = draft.id
        record.draft_version = draft.version
        record.expires_at = min(record.expires_at, draft.expires_at) if record.expires_at else draft.expires_at
        record.status = "waiting"
        record.updated_at = now
        session.flush()
        result = AgentRunRead.model_validate(record)
    return result


def finish_run(
    session: Session,
    *,
    run_id: UUID,
    status: Literal["completed", "failed"],
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> AgentRunRead:
    """结束普通执行，重复收尾不能覆盖已有结果。"""
    if status not in ("completed", "failed"):
        raise AgentRunConflictError("只允许完成或失败")
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )
    with session.begin():
        _require_conversation(session, **scope, for_update=True)
        record = repository.get_run(session, run_id=run_id, for_update=True, **scope)
        if record is None:
            raise AgentRunNotFoundError("执行不存在或不可访问")
        if record.graph_version != GRAPH_VERSION:
            raise AgentRunConflictError("执行版本不兼容")
        if record.status == status:
            return AgentRunRead.model_validate(record)
        if record.status != "running":
            raise AgentRunConflictError("当前状态不能结束执行")
        now = datetime.now(UTC)
        if record.expires_at is not None and record.expires_at <= now:
            raise AgentRunConflictError("执行已过期，不能接受迟到结果")
        record.status = status
        record.error_code = "execution_failed" if status == "failed" else None
        record.updated_at = now
        session.flush()
        result = AgentRunRead.model_validate(record)
    return result


def resolve_approval(
    session: Session,
    data: AgentRunResume,
    *,
    run_id: UUID,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> AgentApprovalResult:
    """同一事务提交草稿决定、正式售后单和执行终态。"""
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )
    target = "completed" if data.decision == "confirm" else "cancelled"
    with session.begin():
        _require_conversation(session, **scope, for_update=True)
        record = repository.get_run(session, run_id=run_id, for_update=True, **scope)
        if record is None:
            raise AgentRunNotFoundError("执行不存在或不可访问")
        if record.graph_version != GRAPH_VERSION or record.ticket_draft_id is None:
            raise AgentRunConflictError("执行尚未绑定可确认的草稿")
        if record.draft_version != data.draft_version:
            raise AgentRunConflictError("确认版本与执行绑定版本不一致")
        if record.status not in ("waiting", target):
            raise AgentRunConflictError("当前执行状态不允许这个决定")
        if record.status == "waiting" and (record.expires_at is None or record.expires_at <= datetime.now(UTC)):
            raise AgentRunConflictError("等待确认已过期")
        ticket_scope = dict(
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            user_id=user_id,
            draft_id=record.ticket_draft_id,
        )
        action = TicketDraftAction(version=record.draft_version)
        if data.decision == "confirm":
            ticket = confirm_ticket_draft(session, action, **ticket_scope, manage_transaction=False)
        else:
            cancel_ticket_draft(session, action, **ticket_scope, manage_transaction=False)
            ticket = None
        if record.status != target:
            record.status = target
            record.updated_at = datetime.now(UTC)
            session.flush()
        result = AgentApprovalResult(run=AgentRunRead.model_validate(record), ticket=ticket)
    return result


def get_or_create_message_run(
    session: Session,
    *,
    request_id: UUID,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> AgentRunRead:
    """只为当前用户已完成且关联草稿的助手消息准备执行。"""
    scope = dict(
        workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id, conversation_id=conversation_id
    )
    with session.begin():
        _require_conversation(session, **scope, for_update=True)
        _expire_active_run(session, **scope)
        statement = select(Message).where(
            Message.conversation_id == conversation_id, Message.request_id == request_id, Message.role == "assistant"
        )
        message = session.scalar(statement)
        if message is None or message.status != "completed" or message.ticket_draft_id is None:
            raise AgentRunConflictError("这条消息尚无可确认的完整草稿")
        existing = repository.get_request_run(session, request_id=request_id, **scope)
        if existing is not None:
            if existing.ticket_draft_id != message.ticket_draft_id:
                raise AgentRunConflictError("执行与消息关联的草稿不一致")
            return AgentRunRead.model_validate(existing)
        if repository.get_active_run(session, **scope) is not None:
            raise AgentRunConflictError("当前对话还有其他未结束的执行")
        statement = select(TicketDraft).where(
            TicketDraft.id == message.ticket_draft_id,
            TicketDraft.workspace_id == workspace_id,
            TicketDraft.knowledge_base_id == knowledge_base_id,
            TicketDraft.created_by == user_id,
        )
        draft = session.scalar(statement.with_for_update().execution_options(populate_existing=True))
        if draft is None or draft.status != "pending" or draft.expires_at <= datetime.now(UTC):
            raise AgentRunConflictError("消息关联的草稿已失效")
        record = AgentRun(
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            created_by=user_id,
            conversation_id=conversation_id,
            request_id=request_id,
            graph_version=GRAPH_VERSION,
            status="running",
            ticket_draft_id=draft.id,
            draft_version=draft.version,
            expires_at=draft.expires_at,
        )
        session.add(record)
        session.flush()
        result = AgentRunRead.model_validate(record)
    return result


def expire_runs(session: Session, *, limit: int = 100) -> int:
    """后台分批收尾；先锁会话，跳过其他请求正在处理的会话。"""
    if not 1 <= limit <= 500:
        raise ValueError("每批数量须为 1～500")

    now = datetime.now(UTC)
    due = (AgentRun.status.in_(repository.ACTIVE_STATUSES), AgentRun.expires_at <= now)

    with session.begin():
        statement = (
            select(Conversation.id)
            .join(AgentRun, AgentRun.conversation_id == Conversation.id)
            .where(*due)
            .order_by(Conversation.id)
            .limit(limit)
            .with_for_update(of=Conversation, skip_locked=True)
        )
        conversation_ids = session.scalars(statement).all()
        if not conversation_ids:
            return 0

        statement = (
            update(AgentRun)
            .where(AgentRun.conversation_id.in_(conversation_ids), *due)
            .values(status="expired", error_code="execution_expired", updated_at=now)
            .returning(AgentRun.id)
            .execution_options(synchronize_session=False)
        )
        return len(session.scalars(statement).all())
