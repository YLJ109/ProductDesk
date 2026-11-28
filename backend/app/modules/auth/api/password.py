from fastapi import APIRouter, Depends, Request, Response

from app.common.web.cookies import set_login_cookie
from app.common.web.dependencies import RedisDep, SessionDep, require_prelogin_csrf
from app.core.config import get_settings
from app.modules.auth.schemas.auth import (
    LoginCodeRequest,
    LoginCodeResponse,
    LoginResponse,
    PasswordResetRequest,
    PasswordResetResponse,
    PasswordSetupRequest,
)
from app.modules.auth.services import codes as codes_service
from app.modules.auth.services import password as password_service
from app.modules.auth.services import session as session_service

router = APIRouter()


@router.post(
    "/password/setup",
    response_model=LoginResponse,
    summary="首次设置密码",
    dependencies=[Depends(require_prelogin_csrf)],
)
def setup_password(
    client: RedisDep, data: PasswordSetupRequest, request: Request, response: Response, session: SessionDep
) -> LoginResponse:
    user_id = password_service.complete_password_setup(session, client, data.ticket, data.password.get_secret_value())
    token = session_service.issue_login_session(
        session, client, user_id, old_token=request.cookies.get(get_settings().session_cookie_name, "")
    )
    set_login_cookie(response, token)
    return LoginResponse(needs_password=False)


@router.post(
    "/password/reset/code",
    response_model=LoginCodeResponse,
    summary="发送重置密码验证码",
    dependencies=[Depends(require_prelogin_csrf)],
)
def request_password_reset_code(client: RedisDep, data: LoginCodeRequest) -> LoginCodeResponse:
    codes_service.request_email_code(client, data, purpose="reset_password")
    return LoginCodeResponse(
        message="重置密码验证码邮件已提交，请查看收件箱或垃圾邮件",
        cooldown_seconds=get_settings().auth_code_cooldown_seconds,
    )


@router.post(
    "/password/reset",
    response_model=PasswordResetResponse,
    summary="通过验证码重置密码",
    dependencies=[Depends(require_prelogin_csrf)],
)
def reset_password(client: RedisDep, data: PasswordResetRequest, session: SessionDep) -> PasswordResetResponse:
    password_service.reset_password(session, client, data)
    return PasswordResetResponse(message="密码已重置，旧登录会话已失效，请使用新密码登录")
