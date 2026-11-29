"""认证 Cookie 的统一读写配置。"""

from fastapi import Response

from app.core.config import get_settings


def set_login_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path=settings.cookie_path,
    )


def set_prelogin_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.prelogin_cookie_name,
        token,
        max_age=settings.prelogin_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path=settings.cookie_path,
    )


def clear_login_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        settings.session_cookie_name,
        path=settings.cookie_path,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
