from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.agent.models import AgentRun
from app.modules.conversations import repository
from app.modules.conversations.exceptions import ConversationConflictError, ConversationNotFoundError
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.conversations.schemas import (
    ConversationCreate,
    ConversationDraftRead,
    ConversationMode,
    ConversationPage,
    ConversationRead,
    ExecutionTrace,
    MessageCreate,
    MessagePage,
    MessageRead,
    ModelUsageGroup,
    SourceReference,
    TurnRead,
    WorkspaceUsageRead,
)
from app.modules.conversations.usage import ModelCallUsage
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseAnswerSource
from app.modules.knowledge.services.knowledge_base import require_readable_knowledge_base
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.repositories import product as product_repository
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.workspaces.services.workspace import require_workspace_manager


def create_conversation(
    session: Session, data: ConversationCreate, *, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID
) -> ConversationRead:
    """检查当前权限后创建对话。"""
    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)

    with session.begin():
        require_readable_knowledge_base(session, **scope)

        if (
            data.product_id is not None
            and product_repository.get_product_by_id(session, data.product_id, workspace_id=workspace_id) is None
        ):
            raise ProductNotFoundError("产品不存在或不可访问")
        record = Conversation(
            product_id=data.product_id,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            created_by=user_id,
            mode=data.mode,
            title=data.title,
        )
        session.add(record)
        session.flush()  # 执行写入，取得编号和数据库默认时间。
        result = ConversationRead.model_validate(record)

    return result


def list_conversations(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    mode: ConversationMode,
    page: int = 1,
    page_size: int = 20,
) -> ConversationPage:
    """列出当前用户在指定知识库中的对话。"""
    if page < 1 or not 1 <= page_size <= 100:
        raise ValueError("页码须大于零，每页数量须为 1～100")

    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)

    with session.begin():
        require_readable_knowledge_base(session, **scope)
        records, total = repository.list_conversations(session, **scope, mode=mode, page=page, page_size=page_size)
        result = ConversationPage(
            items=[ConversationRead.model_validate(record) for record in records],
            total=total,
            page=page,
            page_size=page_size,
        )

    return result


def list_messages(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    after_position: int = 0,
    limit: int = 50,
) -> MessagePage:
    """读取历史消息，并附上当前可访问的售后草稿。"""
    if after_position < 0 or not 1 <= limit <= 100:
        raise ValueError("消息序号不能为负数，每次读取数量须为 1～100")

    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)

    with session.begin():
        require_readable_knowledge_base(session, **scope)
        conversation = repository.get_conversation(session, **scope, conversation_id=conversation_id, for_update=True)
        if conversation is None:
            raise ConversationNotFoundError("对话不存在或不可访问")

        _expire_last_reply(session, conversation)

        records = repository.list_messages(
            session, conversation_id=conversation.id, after_position=after_position, limit=limit + 1
        )
        visible_records = records[:limit]

        # 去重后批量读取，只查询这一页实际展示的消息。
        draft_ids = list(
            dict.fromkeys(
                record.ticket_draft_id
                for record in visible_records
                if getattr(record, "ticket_draft_id", None) is not None
            )
        )
        draft_rows = repository.get_message_drafts(session, **scope, draft_ids=draft_ids)

        drafts = {}
        for draft, product_name, product_sku, ticket_id in draft_rows:
            drafts[draft.id] = ConversationDraftRead(
                id=draft.id,
                product_id=draft.product_id,
                product_name=product_name,
                product_sku=product_sku,
                subject=draft.subject,
                description=draft.description,
                version=draft.version,
                status=draft.status,
                expires_at=draft.expires_at,
                ticket_id=ticket_id if draft.status == "confirmed" else None,
            )

        references = _read_references(
            session, visible_records, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id
        )

        items = []
        for record in visible_records:
            item = MessageRead.model_validate(record)
            item.draft = drafts.get(getattr(record, "ticket_draft_id", None))
            item.references = references[record.id]

            stored_count = len(getattr(record, "sources", None) or [])
            item.unavailable_sources = max(0, stored_count - len(item.references))

            items.append(item)

        result = MessagePage(items=items, has_more=len(records) > limit)

    return result


def start_turn(
    session: Session,
    data: MessageCreate,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
) -> TurnRead:
    """保存一轮问答的起始状态，不在这里调用模型。"""
    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)

    with session.begin():
        require_readable_knowledge_base(session, **scope)
        conversation = repository.get_conversation(session, **scope, conversation_id=conversation_id, for_update=True)
        if conversation is None:
            raise ConversationNotFoundError("对话不存在或不可访问")

        # 持有对话行锁后，先处理上一条超时回答。
        _expire_last_reply(session, conversation)

        existing = repository.get_request_messages(session, conversation_id=conversation.id, request_id=data.request_id)

        if existing:
            valid_pair = len(existing) == 2 and existing[0].role == "user" and existing[1].role == "assistant"
            if not valid_pair or existing[0].content != data.content:
                raise ConversationConflictError("请求编号已使用，请刷新对话后重试")

            return TurnRead(
                created=False,
                mode=conversation.mode,
                product_id=conversation.product_id,
                user_message=MessageRead.model_validate(existing[0]),
                assistant_message=MessageRead.model_validate(existing[1]),
            )

        last_message = repository.get_last_message(session, conversation_id=conversation.id)
        if last_message is not None and last_message.status == "generating":
            raise ConversationConflictError("当前回答尚未结束，请先停止或等待完成")

        position = last_message.position + 1 if last_message is not None else 1
        message_fields = dict(conversation_id=conversation.id, request_id=data.request_id)

        user_message = Message(
            **message_fields, position=position, role="user", content=data.content, status="completed"
        )
        assistant_message = Message(
            **message_fields, position=position + 1, role="assistant", content="", status="generating"
        )
        session.add_all([user_message, assistant_message])

        if last_message is None and conversation.title == "新对话":
            conversation.title = data.content[:50]

        conversation.updated_at = datetime.now(UTC)
        session.flush()

        result = TurnRead(
            created=True,
            mode=conversation.mode,
            product_id=conversation.product_id,
            user_message=MessageRead.model_validate(user_message),
            assistant_message=MessageRead.model_validate(assistant_message),
        )

    return result


def finish_turn(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    request_id: UUID,
    content: str,
    status: Literal["completed", "stopped", "failed"],
    ticket_draft_id: UUID | None = None,
    sources: list[KnowledgeBaseAnswerSource] | None = None,
    execution_trace: ExecutionTrace | None = None,
    model_usage: list[ModelCallUsage] | None = None,
) -> bool:
    """保存回答、草稿关联和来源定位信息。"""
    if status not in ("completed", "stopped", "failed"):
        raise ValueError("收尾状态只能是 completed、stopped 或 failed")

    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)

    with session.begin():
        conversation = repository.get_conversation(session, **scope, conversation_id=conversation_id, for_update=True)
        if conversation is None:
            raise ConversationNotFoundError("对话不存在或不可访问")

        messages = repository.get_request_messages(session, conversation_id=conversation.id, request_id=request_id)
        assistant_message = next((message for message in messages if message.role == "assistant"), None)

        if assistant_message is None:
            raise ConversationConflictError("本次请求没有对应的助手消息")

        if assistant_message.status != "generating":
            return False

        if ticket_draft_id is not None:
            statement = select(TicketDraft.id).where(
                TicketDraft.id == ticket_draft_id,
                TicketDraft.workspace_id == workspace_id,
                TicketDraft.knowledge_base_id == knowledge_base_id,
                TicketDraft.created_by == user_id,
            )
            if session.scalar(statement) is None:
                raise ConversationConflictError("售后草稿不存在或不属于当前对话范围")

        # sources 来自服务器本次检索，不接受客户端提交来源。
        source_records = [
            SourceReference(
                id=source.id, version_id=source.version_id, number=source.number, content_length=len(source.content)
            ).model_dump(mode="json")
            for source in sources or []
        ]

        now = datetime.now(UTC)
        repository.add_model_usage(
            session, message_id=assistant_message.id, workspace_id=workspace_id, records=model_usage or []
        )
        assistant_message.content = content
        assistant_message.status = status
        assistant_message.ticket_draft_id = ticket_draft_id
        assistant_message.sources = source_records
        assistant_message.execution_trace = (
            execution_trace.model_dump(mode="json") if execution_trace is not None else {}
        )
        assistant_message.updated_at = now
        conversation.updated_at = now

        session.flush()

    return True


def prepare_history(
    session: Session,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    conversation_id: UUID,
    before_position: int,
    max_rounds: int,
    max_chars: int,
) -> list[tuple[str, str]]:
    """检查权限，按预算准备模型历史消息。"""
    if before_position < 1 or not 1 <= max_rounds <= 20 or max_chars < 1:
        raise ValueError("消息位置须大于零，历史轮数须为 1～20，字符预算须大于零")

    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)

    with session.begin():
        require_readable_knowledge_base(session, **scope)
        conversation = repository.get_conversation(session, **scope, conversation_id=conversation_id)

        if conversation is None:
            raise ConversationNotFoundError("对话不存在或不可访问")

        pairs = repository.get_history_pairs(
            session, conversation_id=conversation.id, before_position=before_position, limit=max_rounds
        )

        selected = []
        remaining = max_chars

        for question, answer in pairs:
            size = len(question) + len(answer)
            if size > remaining:
                break  # 保留完整问答，不截断半条回答。

            selected.append((question, answer))
            remaining -= size

        history = []
        for question, answer in reversed(selected):
            history.extend([("human", question), ("ai", answer)])

    return history


def _expire_last_reply(session: Session, conversation: Conversation) -> bool:
    """收尾超时回答；调用方须先锁定对话，并负责事务。"""
    message = repository.get_last_message(session, conversation_id=conversation.id)

    if message is None or message.status != "generating":
        return False

    timeout = get_settings().chat_generation_timeout_seconds
    now = datetime.now(UTC)

    if message.created_at + timedelta(seconds=timeout) > now:
        return False

    # 保留数据库中已有的正文，不自动重新执行模型或工具。
    message.status = "failed"
    message.updated_at = now
    conversation.updated_at = now

    session.flush()
    return True


def _read_references(
    session: Session, records: list[Message], *, workspace_id: UUID, knowledge_base_id: UUID
) -> dict[UUID, list[KnowledgeBaseAnswerSource]]:
    """批量恢复仍可访问的来源；调用方负责知识库权限检查和事务。"""
    references = {}

    for record in records:
        valid = []
        for value in getattr(record, "sources", None) or []:
            try:
                valid.append(SourceReference.model_validate(value))
            except ValidationError:
                continue  # 旧记录格式异常时跳过，不影响整段历史读取。
        references[record.id] = valid

    parent_ids = list(dict.fromkeys(reference.id for values in references.values() for reference in values))
    if not parent_ids:
        return {record.id: [] for record in records}

    # 复用已有查询：过滤空间、知识库、删除、发布和生效版本。
    parents = document_repository.get_parent_chunks(
        session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, parent_ids=parent_ids
    )
    parents_by_id = {parent.id: parent for parent in parents}

    result = {}
    for message_id, values in references.items():
        available = []

        for reference in values:
            parent = parents_by_id.get(reference.id)
            if parent is None or parent.version_id != reference.version_id:
                continue

            available.append(
                KnowledgeBaseAnswerSource(
                    id=parent.id,
                    version_id=parent.version_id,
                    number=reference.number,
                    title=parent.title[:200],
                    content=parent.content[: reference.content_length],
                )
            )

        result[message_id] = available

    return result


def manage_conversation(
    session: Session, *, conversation_id: UUID, title: str | None = None, delete: bool = False, **scope
) -> ConversationRead:
    """仅本人管理；删除同时停止本地状态，正式售后单保留。"""
    with session.begin():
        require_readable_knowledge_base(session, **scope)
        record = repository.get_conversation(session, conversation_id=conversation_id, for_update=True, **scope)
        if record is None:
            raise ConversationNotFoundError("对话不存在或不可访问")
        now = datetime.now(UTC)
        if delete:
            record.deleted_at = now
            session.execute(
                update(Message)
                .where(Message.conversation_id == record.id, Message.status == "generating")
                .values(status="stopped", updated_at=now)
            )
            runs = session.scalars(
                select(AgentRun).where(AgentRun.conversation_id == record.id).with_for_update()
            ).all()
            for run in runs:
                if run.status in ("pending", "running", "waiting"):
                    run.status, run.updated_at = "cancelled", now
                    if run.ticket_draft_id:
                        session.execute(
                            update(TicketDraft)
                            .where(TicketDraft.id == run.ticket_draft_id, TicketDraft.status == "pending")
                            .values(status="cancelled")
                        )
        elif title is not None:
            record.title = title
        record.updated_at = now
        session.flush()
        result = ConversationRead.model_validate(record)
    return result


def get_workspace_usage(
    session: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> WorkspaceUsageRead:
    """权限检查与汇总共享事务；默认七天，最多三十一天。"""
    end_at = end_at or datetime.now(UTC)
    start_at = start_at or end_at - timedelta(days=7)
    if start_at.utcoffset() is None or end_at.utcoffset() is None:
        raise ValueError("时间必须包含时区")
    if not timedelta(0) < end_at - start_at <= timedelta(days=31):
        raise ValueError("查询时间范围必须大于 0 且不超过 31 天")
    with session.begin():
        require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
        rows = repository.summarize_model_usage(session, workspace_id=workspace_id, start_at=start_at, end_at=end_at)
        groups = [ModelUsageGroup.model_validate(row) for row in rows]
    return WorkspaceUsageRead(workspace_id=workspace_id, start_at=start_at, end_at=end_at, groups=groups)
