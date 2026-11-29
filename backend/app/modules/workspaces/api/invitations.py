from typing import Annotated  # 为参数附加依赖信息

from fastapi import APIRouter, Depends, Response

from app.common.web.dependencies import SessionDep, require_current_user
from app.modules.auth.schemas.auth import CurrentUserResponse  # 当前登录身份
from app.modules.workspaces.schemas.invitation import InvitationRead  # 邀请响应格式
from app.modules.workspaces.services import invitation as invitation_service  # 邀请业务层

router = APIRouter(prefix="/invitations", tags=["工作空间邀请"])


@router.post("/{token}/accept", response_model=InvitationRead, summary="接受工作空间邀请")
def accept_invitation(
    token: str,
    session: SessionDep,
    response: Response,
    current_user: Annotated[CurrentUserResponse, Depends(require_current_user)],
) -> InvitationRead:
    response.headers["Cache-Control"] = "no-store"  # 不缓存邀请响应

    # 凭证来自网址，用户编号来自登录身份，不能由前端指定其他用户。
    return invitation_service.accept_invitation(session, token, user_id=current_user.id)
