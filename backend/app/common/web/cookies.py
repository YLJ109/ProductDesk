"""认证 Cookie 的统一读写配置。"""

from fastapi import Response

from app.core.config import get_settings


def set_login_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        get_settings().session_cookie_name,
        token,
        max_age=get_settings().session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
        path=get_settings().cookie_path,
    )


def set_prelogin_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        get_settings().prelogin_cookie_name,
        token,
        max_age=get_settings().prelogin_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
        path=get_settings().cookie_path,
    )


def clear_login_cookie(response: Response) -> None:
    response.delete_cookie(
        get_settings().session_cookie_name,
        path=get_settings().cookie_path,
        httponly=True,
        samesite="lax",
        secure=get_settings().cookie_secure,
    )
