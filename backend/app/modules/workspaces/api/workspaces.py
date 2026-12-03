from uuid import UUID  # 空间编号的类型

from fastapi import (
    APIRouter,
    HTTPException,
    Query,  # 设置响应头
    Response,
    status,
)
from pydantic import AwareDatetime

from app.common.web.dependencies import CurrentUserDep, SessionDep
from app.modules.conversations import service as conversation_service
from app.modules.conversations.schemas import WorkspaceUsageRead
from app.modules.workspaces.schemas.invitation import (
    InvitationCreate,
    InvitationManagementRead,
    InvitationPage,
    InvitationRead,
)
from app.modules.workspaces.schemas.workspace import (
    WorkspaceAuditList,
    WorkspaceCreate,
    WorkspaceMemberRead,
    WorkspaceMemberRoleUpdate,
    WorkspaceRead,
    WorkspaceTransfer,
)
from app.modules.workspaces.services import invitation as invitation_service
from app.modules.workspaces.services import workspace as workspace_service

router = APIRouter(prefix="/workspaces", tags=["工作空间"])


@router.post("", response_model=WorkspaceRead, status_code=status.HTTP_201_CREATED, summary="创建工作空间")
def create_workspace(data: WorkspaceCreate, session: SessionDep, current_user: CurrentUserDep) -> WorkspaceRead:
    return workspace_service.create_workspace(session, data, owner_id=current_user.id)


@router.get("", response_model=list[WorkspaceRead], summary="查询我加入的工作空间")
def list_workspaces(session: SessionDep, current_user: CurrentUserDep) -> list[WorkspaceRead]:
    # 查询哪个用户的空间，由登录身份决定，不接受前端指定用户编号。
    return workspace_service.list_workspaces(session, user_id=current_user.id)


@router.get("/{workspace_id}/members", response_model=list[WorkspaceMemberRead], summary="查询工作空间成员列表")
def list_workspace_members(
    workspace_id: UUID, session: SessionDep, current_user: CurrentUserDep
) -> list[WorkspaceMemberRead]:
    return workspace_service.list_workspace_members(session, workspace_id=workspace_id, user_id=current_user.id)


@router.post(
    "/{workspace_id}/members",
    response_model=InvitationRead,
    status_code=status.HTTP_201_CREATED,
    summary="邀请空间成员",
)
def invite_workspace_member(
    workspace_id: UUID, data: InvitationCreate, session: SessionDep, response: Response, current_user: CurrentUserDep
) -> InvitationRead:
    response.headers["Cache-Control"] = "no-store"  # 不缓存邀请信息

    # 空间来自网址，受邀邮箱和角色来自请求体，邀请人来自登录身份。
    return invitation_service.send_invitation(session, data, workspace_id=workspace_id, user_id=current_user.id)


@router.patch("/{workspace_id}/members/{target_user_id}", response_model=WorkspaceMemberRead, summary="修改成员角色")
def update_member_role(
    workspace_id: UUID,
    target_user_id: UUID,
    data: WorkspaceMemberRoleUpdate,
    session: SessionDep,
    current_user: CurrentUserDep,
) -> WorkspaceMemberRead:
    # 操作者取登录身份，目标成员取网址参数，不能混用。
    return workspace_service.update_member_role(
        session, data, workspace_id=workspace_id, user_id=current_user.id, target_user_id=target_user_id
    )


@router.delete(
    "/{workspace_id}/members/{target_user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="移除空间成员"
)
def remove_member(
    workspace_id: UUID, target_user_id: UUID, session: SessionDep, current_user: CurrentUserDep
) -> Response:
    workspace_service.remove_member(
        session,
        workspace_id=workspace_id,  # 要操作的空间编号，来自请求地址
        user_id=current_user.id,  # 操作者编号，来自登录身份
        target_user_id=target_user_id,  # 被移除的成员编号，来自请求地址
    )

    return Response(status_code=status.HTTP_204_NO_CONTENT, headers={"Cache-Control": "no-store"})


@router.patch("/{workspace_id}", response_model=WorkspaceRead, summary="重命名工作空间")
def rename_workspace(workspace_id: UUID, data: WorkspaceCreate, session: SessionDep, current_user: CurrentUserDep):
    """名称只影响展示，编号和子资源关联保持不变。"""
    return workspace_service.manage_workspace(
        session, workspace_id=workspace_id, user_id=current_user.id, name=data.name
    )


@router.delete("/{workspace_id}", status_code=204, summary="逻辑删除工作空间")
def delete_workspace(workspace_id: UUID, session: SessionDep, current_user: CurrentUserDep):
    """所有者删除后全部业务入口失效，正式记录保留。"""
    workspace_service.manage_workspace(session, workspace_id=workspace_id, user_id=current_user.id, delete=True)
    return Response(status_code=204)


@router.get("/{workspace_id}/invitations", response_model=InvitationPage, summary="分页查询空间邀请")
def list_invitations(
    workspace_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    """仅管理者可读取邮箱和邀请状态。"""
    return invitation_service.list_invitations(
        session,
        workspace_id=workspace_id,
        user_id=current_user.id,
        page=page,
        page_size=page_size,
        **({"q": q} if q else {}),
    )


@router.post(
    "/{workspace_id}/invitations/{invitation_id}/revoke",
    response_model=InvitationManagementRead,
    summary="撤销尚未接受的邀请",
)
def revoke_invitation(workspace_id: UUID, invitation_id: UUID, session: SessionDep, current_user: CurrentUserDep):
    """撤销邀请不会移除已经加入的成员。"""
    return invitation_service.revoke_invitation(
        session, workspace_id=workspace_id, user_id=current_user.id, invitation_id=invitation_id
    )


@router.post(
    "/{workspace_id}/invitations/{invitation_id}/resend", response_model=InvitationRead, summary="重新邀请并失效旧凭证"
)
def resend_invitation(workspace_id: UUID, invitation_id: UUID, session: SessionDep, current_user: CurrentUserDep):
    """新邀请保存后发送邮件，邮件失败不谎报投递成功。"""
    return invitation_service.resend_invitation(
        session, workspace_id=workspace_id, user_id=current_user.id, invitation_id=invitation_id
    )


@router.post("/{workspace_id}/leave", status_code=204, summary="主动退出工作空间")
def leave_workspace(workspace_id: UUID, session: SessionDep, current_user: CurrentUserDep):
    """退出后访问权限立即失效。"""
    workspace_service.leave_workspace(session, workspace_id=workspace_id, user_id=current_user.id)
    return Response(status_code=204)


@router.post("/{workspace_id}/transfer", response_model=WorkspaceRead, summary="转移工作空间所有权")
def transfer_workspace(workspace_id: UUID, data: WorkspaceTransfer, session: SessionDep, current_user: CurrentUserDep):
    """必须明确提交目标成员，不接受任意外部用户。"""
    return workspace_service.transfer_workspace(
        session, workspace_id=workspace_id, user_id=current_user.id, target_user_id=data.target_user_id
    )


@router.get("/{workspace_id}/usage", response_model=WorkspaceUsageRead)
def get_workspace_usage(
    workspace_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
    start_at: AwareDatetime | None = None,
    end_at: AwareDatetime | None = None,
) -> WorkspaceUsageRead:
    """只允许有效空间管理者查询汇总，响应不缓存。"""
    response.headers["Cache-Control"] = "no-store"
    try:
        return conversation_service.get_workspace_usage(
            session, workspace_id=workspace_id, user_id=current_user.id, start_at=start_at, end_at=end_at
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.get("/{workspace_id}/audits", response_model=WorkspaceAuditList)
def list_workspace_audits(
    workspace_id: UUID,
    session: SessionDep,
    current_user: CurrentUserDep,
    response: Response,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> WorkspaceAuditList:
    """有效空间管理员读取审计；不缓存，不提供修改或删除接口。"""
    response.headers["Cache-Control"] = "no-store"
    return workspace_service.list_workspace_audits(
        session, workspace_id=workspace_id, user_id=current_user.id, page=page, page_size=page_size
    )
