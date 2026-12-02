from contextlib import nullcontext
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.services.knowledge_base import require_readable_knowledge_base
from app.modules.products.repositories import product as product_repository
from app.modules.tickets.exceptions import TicketDraftConflictError, TicketDraftNotFoundError
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.tickets.schemas import TicketDraftAction, TicketDraftActionResult, TicketRead


def _get_owned_draft(
    session: Session, *, workspace_id: UUID, knowledge_base_id: UUID, user_id: UUID, draft_id: UUID
) -> TicketDraft:
    """查询并锁定当前用户的草稿，事务由调用方管理。"""
    statement = select(TicketDraft).where(
        TicketDraft.id == draft_id,
        TicketDraft.workspace_id == workspace_id,
        TicketDraft.knowledge_base_id == knowledge_base_id,
        TicketDraft.created_by == user_id,
    )
    draft = session.scalar(statement.with_for_update())

    if draft is None:
        raise TicketDraftNotFoundError("草稿不存在或不可访问")

    return draft


def confirm_ticket_draft(
    session: Session,
    data: TicketDraftAction,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    draft_id: UUID,
    manage_transaction: bool = True,
) -> TicketRead:
    """确认保存的草稿；重复确认返回同一张售后单。"""
    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)

    if not manage_transaction and not session.in_transaction():
        raise RuntimeError("外层必须先开启事务")
    with session.begin() if manage_transaction else nullcontext():
        require_readable_knowledge_base(session, **scope)
        draft = _get_owned_draft(session, **scope, draft_id=draft_id)

        if draft.version != data.version:
            raise TicketDraftConflictError("草稿版本已变化，请刷新后重新确认")

        # 已成功的请求允许重试，即使此时已经超过原草稿有效期。
        if draft.status == "confirmed":
            statement = select(Ticket).where(
                Ticket.source_draft_id == draft.id, Ticket.workspace_id == workspace_id, Ticket.created_by == user_id
            )
            ticket = session.scalar(statement)

            if ticket is None:
                raise TicketDraftConflictError("草稿与售后单状态不一致，请联系管理员")

            return TicketRead.model_validate(ticket)

        if draft.status != "pending":
            raise TicketDraftConflictError("当前草稿已取消，不能创建售后单")

        if draft.expires_at <= datetime.now(UTC):
            raise TicketDraftConflictError("草稿已过期，请重新生成")

        product = product_repository.get_product_by_id(session, draft.product_id, workspace_id=workspace_id)
        if product is None or product.status != "active":
            raise TicketDraftConflictError("产品不存在或已归档，请重新整理草稿")

        # 确认时重新检查依据，不能沿用生成草稿时的旧权限与旧版本。
        parent_ids = list(dict.fromkeys(UUID(value) for value in draft.evidence_ids))
        parents = document_repository.get_parent_chunks(
            session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, parent_ids=parent_ids
        )
        if {parent.id for parent in parents} != set(parent_ids):
            raise TicketDraftConflictError("部分参考资料已失效，请重新生成草稿")

        ticket = Ticket(
            source_draft_id=draft.id,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            created_by=user_id,
            product_id=draft.product_id,
            subject=draft.subject,
            description=draft.description,
            evidence_ids=list(draft.evidence_ids),
        )
        session.add(ticket)

        # 售后单创建与草稿确认在同一个事务中提交。
        draft.status = "confirmed"
        draft.updated_at = datetime.now(UTC)

        session.flush()
        result = TicketRead.model_validate(ticket)

    return result


def cancel_ticket_draft(
    session: Session,
    data: TicketDraftAction,
    *,
    workspace_id: UUID,
    knowledge_base_id: UUID,
    user_id: UUID,
    draft_id: UUID,
    manage_transaction: bool = True,
) -> TicketDraftActionResult:
    """取消待确认草稿；重复取消返回当前状态。"""
    scope = dict(workspace_id=workspace_id, knowledge_base_id=knowledge_base_id, user_id=user_id)

    if not manage_transaction and not session.in_transaction():
        raise RuntimeError("外层必须先开启事务")
    with session.begin() if manage_transaction else nullcontext():
        require_readable_knowledge_base(session, **scope)
        draft = _get_owned_draft(session, **scope, draft_id=draft_id)

        if draft.version != data.version:
            raise TicketDraftConflictError("草稿版本已变化，请刷新后重试")

        if draft.status == "confirmed":
            raise TicketDraftConflictError("已创建售后单，不能再取消草稿")

        if draft.status == "pending":
            draft.status = "cancelled"
            draft.updated_at = datetime.now(UTC)
            session.flush()

        result = TicketDraftActionResult.model_validate(draft)

    return result
