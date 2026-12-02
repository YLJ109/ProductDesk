from fastapi import APIRouter, Depends, HTTPException, Request, Response, UploadFile, status

from app.common.web.cookies import clear_login_cookie, set_prelogin_cookie
from app.common.web.dependencies import CurrentUserDep, RedisDep, SessionDep, check_auth_origin, require_current_user
from app.core.config import get_settings
from app.modules.auth.models.user import User
from app.modules.auth.schemas.auth import CsrfTokenResponse, CurrentUserResponse
from app.modules.auth.services import session as session_service
from app.modules.auth.services.avatar import MAX_AVATAR_BYTES, normalize_avatar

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


@router.put("/me/avatar", response_model=CurrentUserResponse, summary="更换自己的头像")
def update_avatar(session: SessionDep, current_user: CurrentUserDep, file: UploadFile, response: Response):

    try:
        avatar = normalize_avatar(file.file.read(MAX_AVATAR_BYTES + 1))
    finally:
        file.file.close()
    with session.begin():
        user = session.get(User, current_user.id)
        if user is None:
            raise HTTPException(401, "请重新登录")
        user.avatar_url = avatar
        session.flush()
        result = CurrentUserResponse.model_validate(user)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.delete("/me/avatar", response_model=CurrentUserResponse, summary="移除自己的头像")
def remove_avatar(session: SessionDep, current_user: CurrentUserDep, response: Response):

    with session.begin():
        user = session.get(User, current_user.id)
        if user is None:
            raise HTTPException(401, "请重新登录")
        user.avatar_url = None
        session.flush()
        result = CurrentUserResponse.model_validate(user)
    response.headers["Cache-Control"] = "no-store"
    return result
