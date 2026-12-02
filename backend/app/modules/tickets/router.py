from uuid import UUID

from fastapi import APIRouter, Response

from app.common.web.dependencies import CurrentUserDep, SessionDep
from app.modules.tickets.schemas import TicketDraftAction, TicketDraftActionResult, TicketRead
from app.modules.tickets.services import confirmation as confirmation_service

router = APIRouter(
    prefix="/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}/ticket-drafts", tags=["售后草稿"]
)


@router.post("/{draft_id}/confirm", response_model=TicketRead, summary="确认草稿并创建售后单")
def confirm_ticket_draft(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    draft_id: UUID,
    data: TicketDraftAction,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
) -> TicketRead:
    response.headers["Cache-Control"] = "no-store"

    return confirmation_service.confirm_ticket_draft(
        session,
        data,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        draft_id=draft_id,
    )


@router.post("/{draft_id}/cancel", response_model=TicketDraftActionResult, summary="取消售后草稿")
def cancel_ticket_draft(
    workspace_id: UUID,
    knowledge_base_id: UUID,
    draft_id: UUID,
    data: TicketDraftAction,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
) -> TicketDraftActionResult:
    response.headers["Cache-Control"] = "no-store"

    return confirmation_service.cancel_ticket_draft(
        session,
        data,
        workspace_id=workspace_id,
        knowledge_base_id=knowledge_base_id,
        user_id=current_user.id,
        draft_id=draft_id,
    )
