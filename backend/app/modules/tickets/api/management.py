from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response

from app.common.web.dependencies import CurrentUserDep, SessionDep
from app.modules.tickets.schemas import TicketActivityPage, TicketDetail, TicketPage, TicketUpdate
from app.modules.tickets.services import management

router = APIRouter(prefix="/workspaces/{workspace_id}/tickets", tags=["售后工单"])


@router.get("", response_model=TicketPage, summary="分页查询可访问工单")
def list_tickets(
    workspace_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Literal["open", "processing", "closed"] | None = None,
):
    """普通成员不读取其他人员的工单。"""
    response.headers["Cache-Control"] = "no-store"
    return management.list_tickets(
        session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        page=page,
        page_size=page_size,
        status=status,
        **({"q": q} if q else {}),
    )


@router.get("/{ticket_id}", response_model=TicketDetail, summary="读取工单详情与处理记录")
def read_ticket(
    workspace_id: UUID, ticket_id: UUID, session: SessionDep, current_user: CurrentUserDep, response: Response
):
    """详情权限与列表保持一致。"""
    response.headers["Cache-Control"] = "no-store"
    return management.read_ticket(session, workspace_id=workspace_id, user_id=current_user.id, ticket_id=ticket_id)


@router.patch("/{ticket_id}", response_model=TicketDetail, summary="分配或处理工单")
def update_ticket(
    workspace_id: UUID, ticket_id: UUID, data: TicketUpdate, session: SessionDep, current_user: CurrentUserDep
):
    """处理状态、备注与记录同事务提交。"""
    return management.update_ticket(
        session, data, workspace_id=workspace_id, user_id=current_user.id, ticket_id=ticket_id
    )


@router.delete("/{ticket_id}", status_code=204, summary="删除工单（保留审计）")
def delete_ticket(
    workspace_id: UUID,
    ticket_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    version: int = Query(..., ge=1),
):
    """权限与版本同时校验，不物理删除正式记录。"""
    management.delete_ticket(
        session, workspace_id=workspace_id, user_id=current_user.id, ticket_id=ticket_id, version=version
    )


@router.get("/{ticket_id}/activities", response_model=TicketActivityPage, summary="继续读取更早处理记录")
def list_activities(
    workspace_id: UUID,
    ticket_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
    cursor: str | None = Query(None, max_length=100),
    limit: int = Query(20, ge=1, le=100),
):
    """游标不授予权限，读取仍执行当前授权。"""
    response.headers["Cache-Control"] = "no-store"
    return management.list_activities(
        session, ticket_id=ticket_id, workspace_id=workspace_id, user_id=current_user.id, cursor=cursor, limit=limit
    )
