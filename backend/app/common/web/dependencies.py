"""接口共用的来源检查和登录检查，不重新实现认证业务。"""

from hashlib import sha256
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import get_db
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.auth.services import session as session_service

SessionDep = Annotated[Session, Depends(get_db)]  # 每个请求独立的数据库会话


def get_redis() -> Redis:
    return redis_client


RedisDep = Annotated[Redis, Depends(get_redis)]  # 共享连接池


def check_auth_origin(request: Request) -> None:
    origin = request.headers.get("origin")

    if origin is not None:
        if origin not in get_settings().trusted_origins:
            raise HTTPException(status_code=403, detail="不允许的请求来源")
        return

    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status_code=403, detail="不允许的跨站请求")


def _check_csrf(candidate: str, expected: str | None, detail: str) -> None:
    """预登录和正式会话共用恒定时间比较，不接受非 ASCII 票据。"""
    if len(candidate) != 43 or not candidate.isascii() or expected is None:
        raise HTTPException(status_code=403, detail=detail)
    if not compare_digest(candidate, expected):
        raise HTTPException(status_code=403, detail=detail)


def require_current_user(request: Request, session: Session = Depends(get_db)) -> CurrentUserResponse:
    token = request.cookies.get(get_settings().session_cookie_name, "")

    try:
        current_user = session_service.get_current_user(session, redis_client, token)

        if request.method not in ("GET", "HEAD", "OPTIONS"):
            check_auth_origin(request)

            candidate = request.headers.get("X-CSRF-Token", "")

            expected = session_service.get_session_csrf(redis_client, token)

            _check_csrf(candidate, expected, "请求防伪校验失败，请刷新页面后重试")

        return current_user

    except LoginRequiredError:
        raise HTTPException(status_code=401, detail="登录状态无效，请重新登录") from None

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请稍后重试") from None


def require_prelogin_csrf(request: Request) -> None:
    check_auth_origin(request)

    token = request.cookies.get(get_settings().prelogin_cookie_name, "")
    candidate = request.headers.get("X-CSRF-Token", "")

    if len(candidate) != 43 or not candidate.isascii():
        raise HTTPException(status_code=403, detail="登录请求防伪校验失败，请刷新页面后重试")

    try:
        expected = session_service.get_prelogin_token(redis_client, token)

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请稍后重试") from None

    if expected is None:
        raise HTTPException(status_code=403, detail="登录凭证已过期，请刷新页面后重试")

    _check_csrf(candidate, expected, "登录请求防伪校验失败，请刷新页面后重试")


def require_auth_rate_limit(request: Request, client: RedisDep) -> None:
    """按连接来源限制认证写请求；不自行信任 X-Forwarded-For。"""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    settings = get_settings()
    address = request.client.host if request.client else "unknown"
    key = "productdesk:auth:ip:" + sha256(address.encode()).hexdigest()
    try:
        with client.pipeline(transaction=True) as pipeline:
            pipeline.incr(key)
            pipeline.expire(key, settings.auth_ip_rate_window_seconds, nx=True)
            pipeline.ttl(key)
            count, _, ttl = pipeline.execute()
    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请稍后重试") from None
    if count > settings.auth_ip_rate_limit:
        raise HTTPException(
            status_code=429, detail="请求过于频繁，请稍后重试", headers={"Retry-After": str(max(1, ttl))}
        )


CurrentUserDep = Annotated[CurrentUserResponse, Depends(require_current_user)]  # 当前登录身份，含写请求 CSRF 校验


def require_checkpointer(request: Request) -> AsyncPostgresSaver:
    """从应用生命周期取得官方检查点实例。"""
    checkpointer = getattr(request.app.state, "checkpointer", None)
    if checkpointer is None:
        raise HTTPException(status_code=503, detail="执行恢复服务尚未就绪", headers={"Cache-Control": "no-store"})
    return checkpointer


CheckpointDep = Annotated[AsyncPostgresSaver, Depends(require_checkpointer)]
