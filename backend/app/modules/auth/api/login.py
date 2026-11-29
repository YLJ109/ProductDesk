from fastapi import APIRouter, Depends, Request, Response, status

from app.common.web.cookies import set_login_cookie
from app.common.web.dependencies import RedisDep, SessionDep, require_prelogin_csrf
from app.core.config import get_settings
from app.modules.auth.schemas.auth import (
    LoginCodeRequest,
    LoginCodeResponse,
    LoginRequest,
    LoginResponse,
    PasswordLoginRequest,
)
from app.modules.auth.services import codes as codes_service
from app.modules.auth.services import login as login_service
from app.modules.auth.services import session as session_service

router = APIRouter()


@router.post(
    "/code",
    response_model=LoginCodeResponse,
    status_code=status.HTTP_200_OK,
    summary="发送登录验证码",
    dependencies=[Depends(require_prelogin_csrf)],
)
def request_login_code(client: RedisDep, data: LoginCodeRequest) -> LoginCodeResponse:
    codes_service.request_email_code(client, data, purpose="login")
    return LoginCodeResponse(
        message="验证码邮件已提交，请查看收件箱或垃圾邮件", cooldown_seconds=get_settings().auth_code_cooldown_seconds
    )


@router.post(
    "/login/code", response_model=LoginResponse, summary="验证码登录", dependencies=[Depends(require_prelogin_csrf)]
)
def login_with_code(
    client: RedisDep, data: LoginRequest, request: Request, response: Response, session: SessionDep
) -> LoginResponse:
    result = login_service.prepare_email_login(session, client, data)
    if result.needs_password:
        return LoginResponse(needs_password=True, setup_ticket=result.setup_ticket)
    token = session_service.issue_login_session(
        session, client, result.user_id, old_token=request.cookies.get(get_settings().session_cookie_name, "")
    )
    set_login_cookie(response, token)
    return LoginResponse(needs_password=False)


@router.post(
    "/login/password",
    response_model=LoginResponse,
    summary="邮箱密码登录",
    dependencies=[Depends(require_prelogin_csrf)],
)
def login_with_password(
    client: RedisDep, data: PasswordLoginRequest, request: Request, response: Response, session: SessionDep
) -> LoginResponse:
    user_id = login_service.authenticate_password(
        session, client, data, prelogin_token=request.cookies.get(get_settings().prelogin_cookie_name, "")
    )
    token = session_service.issue_login_session(
        session, client, user_id, old_token=request.cookies.get(get_settings().session_cookie_name, "")
    )
    set_login_cookie(response, token)
    return LoginResponse(needs_password=False)
