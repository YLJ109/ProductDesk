"""认证 HTTP 接口：收请求、调用业务层、设置 Cookie、把业务异常翻译为状态码。

本文件不计算密码哈希、不直接执行 Redis 命令，也不声明业务异常。
验证码、密码登录/重置、滑块校验及会话接口集中在本文件。
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app import exceptions as errors
from app.api.dependencies import (
    check_auth_origin,
    require_current_user,
    require_prelogin_csrf,
)

# 【修改】来源检查供获取接口使用；预登录检查供登录前写接口使用。
from app.config import get_settings
from app.database import get_db
from app.redis_client import redis_client
from app.repositories import auth as auth_repository
from app.schemas.auth import (
    CsrfTokenResponse,  # 防伪令牌响应类型。
    CurrentUserResponse,
    HumanChallengeRequest,
    HumanChallengeResponse,
    HumanVerifyRequest,
    HumanVerifyResponse,
    LoginCodeRequest,
    LoginCodeResponse,
    LoginRequest,
    LoginResponse,
    PasswordLoginRequest,
    PasswordResetRequest,
    PasswordResetResponse,
    PasswordSetupRequest,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post(
    "/human/challenge",
    response_model=HumanChallengeResponse,
    dependencies=[Depends(require_prelogin_csrf)],
    summary="获取滑块拼图",
)
def create_human_challenge(data: HumanChallengeRequest, request: Request, response: Response) -> HumanChallengeResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return auth_service.create_human_challenge(
            redis_client, str(data.email), request.cookies.get("productdesk_prelogin", "")
        )
    except errors.HumanChallengeRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "human_rate_limited", "message": str(exc)},
            headers={"Retry-After": "60", "Cache-Control": "no-store"},
        ) from None
    except errors.HumanChallengeInvalidError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "human_challenge_invalid", "message": str(exc)},
            headers={"Cache-Control": "no-store"},
        ) from None
    except RedisError:
        raise HTTPException(
            status_code=503, detail="验证服务暂时不可用，请稍后重试", headers={"Cache-Control": "no-store"}
        ) from None


@router.post(
    "/human/verify",
    response_model=HumanVerifyResponse,
    dependencies=[Depends(require_prelogin_csrf)],
    summary="校验滑块并签发一次性票据",
)
def verify_human_challenge(data: HumanVerifyRequest, request: Request, response: Response) -> HumanVerifyResponse:
    response.headers["Cache-Control"] = "no-store"
    try:
        return auth_service.verify_human_challenge(redis_client, data, request.cookies.get("productdesk_prelogin", ""))
    except errors.HumanChallengeInvalidError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "human_challenge_invalid", "message": str(exc)},
            headers={"Cache-Control": "no-store"},
        ) from None
    except RedisError:
        raise HTTPException(
            status_code=503, detail="验证服务暂时不可用，请稍后重试", headers={"Cache-Control": "no-store"}
        ) from None


# 一、HTTP 辅助函数：写入 Cookie，并撤销当前浏览器原来的会话
def set_login_cookie(request: Request, response: Response, token: str) -> None:
    # 当前浏览器已经登录时，替换并删除原来的会话。
    old_token = request.cookies.get("productdesk_session")

    if old_token:
        auth_repository.delete_session(redis_client, old_token)

    response.set_cookie(
        key="productdesk_session",
        value=token,
        max_age=get_settings().session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/api/v1",
    )

    # 认证响应包含敏感凭证，不允许缓存。
    response.headers["Cache-Control"] = "no-store"


# 三、申请验证码接口：HTTP 异常状态码在这一层决定


@router.post(
    "/code",
    response_model=LoginCodeResponse,
    status_code=status.HTTP_200_OK,
    summary="发送登录验证码",
    dependencies=[Depends(require_prelogin_csrf)],
)
def request_login_code(data: LoginCodeRequest) -> LoginCodeResponse:

    try:
        auth_service.request_email_code(redis_client, data, purpose="login")

    except errors.LoginCodeCooldownError:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="验证码申请过于频繁，请稍后重试",
            headers={"Retry-After": "60"},
        ) from None

    except errors.MailDeliveryError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="验证码发送失败，请稍后重试"
        ) from None

    except RedisError:
        # Redis 故障时停止发送，不绕过冷却或验证码保存。
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="验证码服务暂时不可用，请稍后重试",
        ) from None

    # 正常返回只表示邮件服务器接受了提交，仍需检查收件箱。
    return LoginCodeResponse(
        message="验证码邮件已提交，请查看收件箱或垃圾邮件",
        cooldown_seconds=60,
    )


# 四、验证码登录接口：新账号先设置密码，已有密码则签发 Cookie


# 【修改】提交验证码登录前，先验证预登录 CSRF。
@router.post(
    "/login/code",
    response_model=LoginResponse,
    summary="验证码登录",
    dependencies=[Depends(require_prelogin_csrf)],
)
def login_with_code(
    data: LoginRequest, request: Request, response: Response, session: Session = Depends(get_db)
) -> LoginResponse:
    check_auth_origin(request)
    response.headers["Cache-Control"] = "no-store"

    try:
        result = auth_service.prepare_email_login(session, redis_client, data)

        if result.needs_password:
            # 没有密码时只返回临时凭证，不创建正式登录会话。
            return LoginResponse(needs_password=True, setup_ticket=result.setup_ticket)

        token = auth_service.issue_login_session(session, redis_client, result.user_id)
        set_login_cookie(request, response, token)

        return LoginResponse(needs_password=False)

    except errors.LoginCodeInvalidError:
        raise HTTPException(status_code=400, detail="验证码错误或已失效") from None

    except errors.AccountUnavailableError:
        raise HTTPException(status_code=403, detail="账号当前无法登录") from None

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请重新获取验证码后重试") from None


# 五、首次设置密码接口：保存成功后再创建正式会话


@router.post(
    "/password/setup",
    response_model=LoginResponse,
    summary="首次设置密码",
    dependencies=[Depends(require_prelogin_csrf)],
)
def setup_password(
    data: PasswordSetupRequest, request: Request, response: Response, session: Session = Depends(get_db)
) -> LoginResponse:
    check_auth_origin(request)

    try:
        user_id = auth_service.complete_password_setup(
            session,
            redis_client,
            data.ticket,
            data.password.get_secret_value(),
        )

        token = auth_service.issue_login_session(session, redis_client, user_id)
        set_login_cookie(request, response, token)

        return LoginResponse(needs_password=False)

    except errors.PasswordSetupTicketError:
        raise HTTPException(status_code=400, detail="设置密码凭证已失效，请重新验证邮箱") from None

    except (errors.PasswordSetupNotAllowedError, errors.AccountUnavailableError):
        raise HTTPException(status_code=403, detail="账号当前状态不允许此操作，请重新登录") from None

    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="密码须为 8～20 位，且至少包含一个英文字母或英文符号",
        ) from None

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请重新获取验证码后重试") from None


# 六、当前用户接口：读取 Cookie 并调用业务层确认身份


@router.get("/me", response_model=CurrentUserResponse, summary="获取当前登录用户信息")
def get_current_user(request: Request, response: Response, session: Session = Depends(get_db)) -> CurrentUserResponse:
    response.headers["Cache-Control"] = "no-store"

    token = request.cookies.get("productdesk_session", "")

    try:
        return auth_service.get_current_user(session, redis_client, token)
    except errors.LoginRequiredError:
        raise HTTPException(status_code=401, detail="未登录") from None

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请稍后重试") from None


# 七、登录后获取当前会话的 CSRF Token。
@router.get("/csrf", response_model=CsrfTokenResponse, summary="获取 CSRF 防伪令牌")
def get_csrf_token(request: Request, response: Response, session: Session = Depends(get_db)) -> CsrfTokenResponse:
    response.headers["Cache-Control"] = "no-store"

    token = request.cookies.get("productdesk_session", "")
    try:
        csrf_token = auth_service.get_csrf_token(session, redis_client, token)
        return CsrfTokenResponse(csrf_token=csrf_token)
    except errors.LoginRequiredError:
        raise HTTPException(status_code=401, detail="登录状态无效,请重新登录") from None
    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请稍后重试") from None


@router.get("/prelogin/csrf", response_model=CsrfTokenResponse, summary="获取 CSRF 防伪令牌")
def get_prelogin_csrf(request: Request, response: Response) -> CsrfTokenResponse:
    response.headers["Cache-Control"] = "no-store"

    check_auth_origin(request)

    token = request.cookies.get("productdesk_prelogin", "")

    try:
        csrf_token = auth_repository.get_prelogin_csrf(redis_client, token)

        if csrf_token is not None:
            return CsrfTokenResponse(csrf_token=csrf_token)

        ttl_seconds = get_settings().prelogin_ttl_seconds
        token, csrf_token = auth_repository.create_prelogin(
            redis_client,
            ttl_seconds=ttl_seconds,
        )

        response.set_cookie(
            key="productdesk_prelogin",
            value=token,
            max_age=ttl_seconds,
            httponly=True,
            samesite="lax",
            secure=False,
            path="/api/v1",
        )
        return CsrfTokenResponse(csrf_token=csrf_token)
    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请稍后重试") from None


@router.delete(
    "/session",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="退出当前登录",
    dependencies=[Depends(require_current_user)],
)
def logout(request: Request, response: Response) -> None:
    # require_current_user 已在进入函数前完成：
    # 登录身份、请求来源、正式会话 CSRF Token 的检查。
    token = request.cookies.get("productdesk_session", "")

    try:
        # 先撤销服务端会话，旧凭证即使被保留，也无法继续使用。
        # 这里只调用 Repository，不直接编写 Redis 命令。
        auth_repository.delete_session(redis_client, token)

    except RedisError:
        # 删除失败时返回错误，不把退出报告为成功。
        raise HTTPException(status_code=503, detail="退出失败，请稍后重试") from None

    # 删除 Cookie 时，名称和 path 必须与设置登录 Cookie 时一致。
    # delete_cookie 会通过响应头告诉浏览器：这个 Cookie 已过期。
    response.delete_cookie(
        key="productdesk_session",
        path="/api/v1",
        httponly=True,
        samesite="lax",
        secure=False,
    )

    response.headers["Cache-Control"] = "no-store"

    # 204 表示操作成功且没有响应正文，不返回 JSON。


# 【新增】密码登录：使用预登录 CSRF，成功后创建正式登录会话。
@router.post(
    "/login/password",
    response_model=LoginResponse,
    summary="邮箱密码登录",
    dependencies=[Depends(require_prelogin_csrf)],
)
def login_with_password(
    data: PasswordLoginRequest, request: Request, response: Response, session: Session = Depends(get_db)
) -> LoginResponse:
    # 认证响应不允许缓存。
    response.headers["Cache-Control"] = "no-store"

    try:
        # 验证密码、检查失败次数；成功返回已有用户 ID。
        user_id = auth_service.authenticate_password(
            session,
            redis_client,
            data,
            prelogin_token=request.cookies.get("productdesk_prelogin", ""),
        )

        # 复用已有会话签发逻辑，不另建一套密码登录 Cookie。
        token = auth_service.issue_login_session(session, redis_client, user_id)
        set_login_cookie(request, response, token)

        # 密码登录成功的账号已经设置过密码。
        return LoginResponse(needs_password=False)

    except (errors.PasswordLoginInvalidError, errors.AccountUnavailableError):
        # 不区分账号不存在、密码错误、账号不可用，避免直接暴露账号状态。
        raise HTTPException(
            status_code=401,
            detail="邮箱或密码错误",
            headers={"Cache-Control": "no-store"},
        ) from None

    except errors.HumanVerificationRequiredError:
        # code（错误标识）供前端判断，不依赖中文提示文字。
        # 当前尚未接入人机验证服务，不在这里绕过限制。
        raise HTTPException(
            status_code=403,
            detail={
                "code": "human_verification_required",
                "message": "请完成人机验证后重试",
            },
            headers={"Cache-Control": "no-store"},
        ) from None

    except RedisError:
        # Redis 故障与密码错误分开，不允许跳过失败次数检查。
        raise HTTPException(
            status_code=503,
            detail="登录服务暂时不可用，请稍后重试",
            headers={"Cache-Control": "no-store"},
        ) from None


# 【新增】申请重置验证码，不在申请阶段透露账号是否存在。
@router.post(
    "/password/reset/code",
    response_model=LoginCodeResponse,
    summary="发送重置密码验证码",
    dependencies=[Depends(require_prelogin_csrf)],
)
def request_password_reset_code(data: LoginCodeRequest, response: Response) -> LoginCodeResponse:
    response.headers["Cache-Control"] = "no-store"

    try:
        # 用途由后端固定，前端不能把它改成其他用途。
        auth_service.request_email_code(redis_client, data, purpose="reset_password")

    except errors.LoginCodeCooldownError:
        raise HTTPException(
            status_code=429,
            detail="验证码申请过于频繁，请稍后重试",
            headers={"Retry-After": "60", "Cache-Control": "no-store"},
        ) from None

    except errors.MailDeliveryError:
        raise HTTPException(
            status_code=503,
            detail="验证码发送失败，请稍后重试",
            headers={"Cache-Control": "no-store"},
        ) from None

    except RedisError:
        raise HTTPException(
            status_code=503,
            detail="验证码服务暂时不可用，请稍后重试",
            headers={"Cache-Control": "no-store"},
        ) from None

    return LoginCodeResponse(
        message="重置密码验证码邮件已提交，请查看收件箱或垃圾邮件",
        cooldown_seconds=60,
    )


# 【新增】通过重置验证码保存新密码，不自动登录。
@router.post(
    "/password/reset",
    response_model=PasswordResetResponse,
    summary="通过验证码重置密码",
    dependencies=[Depends(require_prelogin_csrf)],
)
def reset_password(
    data: PasswordResetRequest, response: Response, session: Session = Depends(get_db)
) -> PasswordResetResponse:
    response.headers["Cache-Control"] = "no-store"

    try:
        # Service 负责验证码、密码规则、数据库事务和会话版本更新。
        auth_service.reset_password(session, redis_client, data)

    except errors.LoginCodeInvalidError:
        raise HTTPException(
            status_code=400,
            detail="重置验证码错误或已失效，请重新获取",
            headers={"Cache-Control": "no-store"},
        ) from None

    except errors.AccountUnavailableError:
        raise HTTPException(
            status_code=403,
            detail="账号当前无法重置密码",
            headers={"Cache-Control": "no-store"},
        ) from None

    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="密码须为 8～20 位，且至少包含一个英文字母或英文符号",
            headers={"Cache-Control": "no-store"},
        ) from None

    except RedisError:
        # Redis 清理发生在数据库提交之后时，新密码可能已经生效。
        # 因此不能直接告诉用户“密码没有修改成功”。
        raise HTTPException(
            status_code=503,
            detail="未能确认重置结果，请尝试使用新密码登录；如失败，请重新获取验证码",
            headers={"Cache-Control": "no-store"},
        ) from None

    return PasswordResetResponse(
        message="密码已重置，旧登录会话已失效，请使用新密码登录",
    )
