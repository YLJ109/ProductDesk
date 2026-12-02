from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.conversations.models.model_call import ModelCallRecord
from app.modules.conversations.schemas import ConversationMode
from app.modules.conversations.usage import ModelCallUsage
from app.modules.products.models.product import Product
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_draft import TicketDraft


def _conversation_query(*, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID):
    """统一限制查询范围，避免漏掉对话所有者条件。"""
    return select(Conversation).where(
        Conversation.workspace_id == workspace_id,
        Conversation.knowledge_base_id == knowledge_base_id,
        Conversation.created_by == user_id,
        Conversation.deleted_at.is_(None),
    )


def get_conversation(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    for_update: bool = False,
) -> Conversation | None:
    statement = _conversation_query(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)
    statement = statement.where(Conversation.id == conversation_id)

    if for_update:
        statement = statement.with_for_update()  # 锁住这条对话记录，直到事务结束。

    return session.scalar(statement)


def list_conversations(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    mode: ConversationMode,
    page: int,
    page_size: int,
) -> tuple[list[Conversation], int]:
    statement = _conversation_query(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)
    statement = statement.where(Conversation.mode == mode)

    # 总数与列表使用同一组过滤条件。
    total = session.scalar(select(func.count()).select_from(statement.subquery()))

    # 更新时间相同时，用编号确定顺序。
    statement = statement.order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    statement = statement.offset((page - 1) * page_size).limit(page_size)

    return list(session.scalars(statement).all()), int(total or 0)


def list_messages(session: Session, *, conversation_id: UUID, after_position: int, limit: int) -> list[Message]:
    """调用前由业务层验证对话所有权及知识库权限。"""
    statement = select(Message).where(Message.conversation_id == conversation_id, Message.position > after_position)
    statement = statement.order_by(Message.position).limit(limit)
    return list(session.scalars(statement).all())


def get_request_messages(session: Session, *, conversation_id: UUID, request_id: UUID) -> list[Message]:
    """查询同一次发送已经保存的消息。"""
    statement = select(Message).where(Message.conversation_id == conversation_id, Message.request_id == request_id)
    return list(session.scalars(statement.order_by(Message.position)).all())


def get_last_message(session: Session, *, conversation_id: UUID) -> Message | None:
    """读取最后一条消息，取得当前状态和顺序编号。"""
    statement = select(Message).where(Message.conversation_id == conversation_id)
    return session.scalar(statement.order_by(Message.position.desc()).limit(1))


def get_history_pairs(
    session: Session, *, conversation_id: UUID, before_position: int, limit: int
) -> list[tuple[str, str]]:
    """读取最近已完成的问答，按从新到旧排列。"""
    question = aliased(Message)
    answer = aliased(Message)

    statement = select(question.content, answer.content).join(
        answer, (answer.conversation_id == question.conversation_id) & (answer.request_id == question.request_id)
    )
    statement = statement.where(
        question.conversation_id == conversation_id,
        question.role == "user",
        answer.role == "assistant",
        question.status == "completed",
        answer.status == "completed",
        question.position < answer.position,
        answer.position < before_position,
    )
    statement = statement.order_by(answer.position.desc()).limit(limit)

    return [(question_text, answer_text) for question_text, answer_text in session.execute(statement).all()]


def get_message_drafts(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID, draft_ids: list[UUID]
) -> list[tuple[TicketDraft, str, str, UUID | None]]:
    """批量读取消息关联的草稿，同时取得当前产品名称和型号。"""
    if not draft_ids:
        return []

    statement = select(TicketDraft, Product.name, Product.sku, Ticket.id)
    statement = statement.join(Product, Product.id == TicketDraft.product_id)
    # 外连接保留未确认草稿；售后单同样限制为当前用户和空间。
    statement = statement.outerjoin(
        Ticket,
        (Ticket.source_draft_id == TicketDraft.id)
        & (Ticket.workspace_id == workspace_id)
        & (Ticket.knowledge_base_id == knowledge_base_id)
        & (Ticket.created_by == user_id),
    )
    statement = statement.where(
        TicketDraft.id.in_(draft_ids),
        TicketDraft.workspace_id == workspace_id,
        TicketDraft.knowledge_base_id == knowledge_base_id,
        TicketDraft.created_by == user_id,
        Product.workspace_id == workspace_id,
    )

    return [(draft, name, sku, ticket_id) for draft, name, sku, ticket_id in session.execute(statement).all()]


def add_model_usage(session: Session, *, message_id: UUID, workspace_id: UUID, records: list[ModelCallUsage]) -> None:
    """参加调用方事务，不自行提交；空间和消息编号由服务端传入。"""
    session.add_all(
        [ModelCallRecord(message_id=message_id, workspace_id=workspace_id, **record.model_dump()) for record in records]
    )


def summarize_model_usage(session: Session, *, workspace_id: UUID, start_at, end_at):
    """只聚合服务端授权的空间与半开时间窗口，不提交事务。"""
    record = ModelCallRecord
    statement = (
        select(
            record.provider,
            record.model,
            func.count(record.id).label("calls"),
            func.count(record.id).filter(record.status == "failed").label("failed_calls"),
            func.count(record.id).filter(record.status == "stopped").label("stopped_calls"),
            func.count(record.total_tokens).label("known_usage_calls"),
            func.sum(record.total_tokens).label("reported_total_tokens"),
            func.sum(record.duration_ms).label("total_duration_ms"),
        )
        .where(record.workspace_id == workspace_id, record.created_at >= start_at, record.created_at < end_at)
        .group_by(record.provider, record.model)
        .order_by(record.provider, record.model)
    )
    return session.execute(statement).mappings().all()
