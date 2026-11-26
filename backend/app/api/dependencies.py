"""接口共用的来源检查和登录检查，不重新实现认证业务。"""

from fastapi import Depends, HTTPException, Request
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app import exceptions as errors
from app.database import get_db
from app.redis_client import redis_client
from app.schemas.auth import CurrentUserResponse
from app.services import auth as auth_service
from app.config import get_settings
# compare_digest：比较防伪令牌，避免普通字符串比较的时间差问题。
from secrets import compare_digest

# 读取 Redis 中当前登录会话的数据。
from app.repositories import auth as auth_repository
# 原来 api/auth.py 中的来源检查，移到公共位置。
def check_auth_origin(request: Request) -> None:

    origin = request.headers.get("origin")

    # 有明确来源时，优先根据统一配置检查。
    if origin is not None:
        if origin not in get_settings().trusted_origins:
            raise HTTPException(status_code=403, detail="不允许的请求来源")
        return

    # 没有 Origin 时，再根据浏览器的请求上下文拒绝跨站请求。
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status_code=403, detail="不允许的跨站请求")



# 所有产品请求检查登录；修改数据的请求额外检查来源和 CSRF。
def require_current_user(request: Request, session: Session = Depends(get_db)) -> CurrentUserResponse:
    # Cookie 中的随机登录凭证，用来查找 Redis 会话。
    token = request.cookies.get("productdesk_session", "")

    try:
        # 先确认用户身份，检查账号状态和会话版本。
        # 未登录时直接失败，不继续执行产品接口。
        current_user = auth_service.get_current_user(session, redis_client, token)

        # GET、HEAD、OPTIONS 不修改数据，只需要身份检查。
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            # 【新增】来源检查与防伪令牌校验同时保留。
            check_auth_origin(request)

            # 读取请求头；不存在时得到空字符串。
            candidate = request.headers.get("X-CSRF-Token", "")

            # 取得当前登录会话保存的正确令牌。
            stored = auth_repository.get_session(redis_client, token)

            # 会话可能在身份检查后过期或被撤销。
            if stored is None:
                raise errors.LoginRequiredError("登录状态已失效")

            # token_urlsafe(32) 生成的令牌长度为 43，且全部为 ASCII 字符。
            # 先检查格式，避免将异常格式交给 compare_digest。
            if len(candidate) != 43 or not candidate.isascii():
                raise HTTPException(status_code=403, detail="请求防伪校验失败，请刷新页面后重试")

            # 将请求头中的令牌，与本次登录会话保存的令牌比较。
            # 其他会话的令牌也不能通过。
            if not compare_digest(candidate, stored.csrf_token):
                raise HTTPException(status_code=403, detail="请求防伪校验失败，请刷新页面后重试")

        return current_user

    except errors.LoginRequiredError:
        raise HTTPException(status_code=401, detail="登录状态无效，请重新登录") from None

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请稍后重试") from None


# 登录前的写请求，检查来源、预登录 Cookie 和防伪令牌。
def require_prelogin_csrf(request: Request) -> None:
    check_auth_origin(request)

    # Cookie 用来找到 Redis 记录，请求头携带待验证的防伪令牌。
    token = request.cookies.get("productdesk_prelogin", "")
    candidate = request.headers.get("X-CSRF-Token", "")

    if len(candidate) != 43 or not candidate.isascii():
        raise HTTPException(status_code=403, detail="登录请求防伪校验失败，请刷新页面后重试")

    try:
        expected = auth_repository.get_prelogin_csrf(redis_client, token)

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请稍后重试") from None

    # 没有对应记录，说明凭证不存在、格式错误或已过期。
    if expected is None:
        raise HTTPException(status_code=403, detail="登录凭证已过期，请刷新页面后重试")

    # 必须与当前预登录 Cookie 对应的令牌一致。
    if not compare_digest(candidate, expected):
        raise HTTPException(status_code=403, detail="登录请求防伪校验失败，请刷新页面后重试")