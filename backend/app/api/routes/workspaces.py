from typing import Annotated
from fastapi import APIRouter,Depends,status
from app.api.dependencies import SessionDep, require_current_user
from app.schemas.auth import CurrentUserResponse  # 当前登录用户的数据格式
from uuid import UUID  # 空间编号的类型
from app.services import workspace as workspace_service
from app.schemas.workspace import WorkspaceCreate, WorkspaceRead, WorkspaceMemberRead


from fastapi import Response  # 设置响应头
from app.schemas.invitation import InvitationCreate, InvitationRead
from app.services import invitation as invitation_service


router = APIRouter(prefix="/workspaces",tags=["工作空间"])

@router.post("",response_model=WorkspaceRead,status_code=status.HTTP_201_CREATED,summary="创建工作空间")
def create_workspace(data:WorkspaceCreate,session:SessionDep,
                     current_user:Annotated[CurrentUserResponse,Depends(require_current_user)])->WorkspaceRead:
    return workspace_service.create_workspace(session,data,owner_id=current_user.id)

@router.get("", response_model=list[WorkspaceRead], summary="查询我加入的工作空间")
def list_workspaces(session: SessionDep, current_user: Annotated[CurrentUserResponse, Depends(require_current_user)]) -> list[WorkspaceRead]:
    # 查询哪个用户的空间，由登录身份决定，不接受前端指定用户编号。
    return workspace_service.list_workspaces(session, user_id=current_user.id)


@router.get("/{workspace_id}/members",response_model=list[WorkspaceMemberRead],summary="查询工作空间成员列表")
def list_workspace_members(workspace_id: UUID,session:SessionDep,
                           current_user:Annotated[CurrentUserResponse,Depends(require_current_user)])->list[WorkspaceMemberRead]:
    return workspace_service.list_workspace_members(session,workspace_id=workspace_id,user_id=current_user.id)

@router.post("/{workspace_id}/members", response_model=InvitationRead, status_code=status.HTTP_201_CREATED, summary="邀请空间成员")
def invite_workspace_member(workspace_id: UUID, data: InvitationCreate, session: SessionDep, response: Response, current_user: Annotated[CurrentUserResponse, Depends(require_current_user)]) -> InvitationRead:
    response.headers["Cache-Control"] = "no-store"  # 不缓存邀请信息

    # 空间来自网址，受邀邮箱和角色来自请求体，邀请人来自登录身份。
    return invitation_service.send_invitation(
        session,
        data,
        workspace_id=workspace_id,
        user_id=current_user.id,
    )

