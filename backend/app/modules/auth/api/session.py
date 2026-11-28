from fastapi import APIRouter, Depends, Request, Response, status

from app.common.web.cookies import clear_login_cookie, set_prelogin_cookie
from app.common.web.dependencies import RedisDep, SessionDep, check_auth_origin, require_current_user
from app.core.config import get_settings
from app.modules.auth.schemas.auth import CsrfTokenResponse, CurrentUserResponse
from app.modules.auth.services import session as session_service

router = APIRouter()


@router.get("/me", response_model=CurrentUserResponse, summary="获取当前登录用户信息")
def get_current_user(client: RedisDep, request: Request, session: SessionDep) -> CurrentUserResponse:
    token = request.cookies.get(get_settings().session_cookie_name, "")
    return session_service.get_current_user(session, client, token)


@router.get("/csrf", response_model=CsrfTokenResponse, summary="获取 CSRF 防伪令牌")
def get_csrf_token(client: RedisDep, request: Request, session: SessionDep) -> CsrfTokenResponse:
    token = request.cookies.get(get_settings().session_cookie_name, "")
    csrf_token = session_service.get_csrf_token(session, client, token)
    return CsrfTokenResponse(csrf_token=csrf_token)


@router.get("/prelogin/csrf", response_model=CsrfTokenResponse, summary="获取 CSRF 防伪令牌")
def get_prelogin_csrf(client: RedisDep, request: Request, response: Response) -> CsrfTokenResponse:
    check_auth_origin(request)
    token = request.cookies.get(get_settings().prelogin_cookie_name, "")
    token, csrf_token, created = session_service.ensure_prelogin(client, token)
    if created:
        set_prelogin_cookie(response, token)
    return CsrfTokenResponse(csrf_token=csrf_token)


@router.delete(
    "/session",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="退出当前登录",
    dependencies=[Depends(require_current_user)],
)
def logout(client: RedisDep, request: Request, response: Response) -> None:
    token = request.cookies.get(get_settings().session_cookie_name, "")
    session_service.revoke_session(client, token)
    clear_login_cookie(response)
