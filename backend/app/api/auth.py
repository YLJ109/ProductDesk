# APIRouter：定义认证模块的路由。
# HTTPException：将业务失败转换为 HTTP 错误响应。
# status：提供有名称的 HTTP 状态码常量。
from fastapi import APIRouter, HTTPException, status
from redis.exceptions import RedisError
from app.redis_client import redis_client
from app.schemas.auth import LoginCodeRequest, LoginCodeResponse
from app.services import login_codes as login_code_service
from app.services.mailer import MailDeliveryError
# 【新增】Request 读取请求头和 Cookie，Response 写入 Cookie。
from fastapi import Depends, Request, Response

from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.auth_sessions import delete_session
from app.schemas.auth import LoginRequest, LoginResponse, PasswordSetupRequest
from app.services import auth as auth_service
from app.services import password_setup as setup_service

# 【新增】认证模块路由。
# prefix：本模块的路径前缀。
# tags：Swagger 页面中显示的分组名称。
router = APIRouter(prefix="/auth", tags=["认证"])

@router.post("/code",response_model=LoginCodeResponse,status_code=status.HTTP_200_OK,summary="发送登录验证码")
def request_login_code  (data:LoginCodeRequest)->LoginCodeResponse:

    try:
        login_code_service.request_login_code(redis_client,data)

    except login_code_service.LoginCodeCooldownError:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="验证码申请过于频繁，请稍后重试",
                            headers={"Retry-After": "60"}) from None

    except MailDeliveryError:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,detail="验证码发送失败，请稍后重试") from None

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

# 目前只允许本机开发页面发起认证操作。
# Origin（来源）由浏览器发送，包含协议、主机和端口。
# 无 Origin 的非浏览器调用仍可使用接口。
def check_auth_origin(request: Request) -> None:
    allowed = {
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    }

    origin = request.headers.get("origin")

    if origin is not None and origin not in allowed:
        raise HTTPException(status_code=403, detail="不允许的请求来源")

    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status_code=403, detail="不允许的跨站请求")


# 将正式登录凭证写入浏览器 Cookie。
def set_login_cookie(request: Request, response: Response, token: str) -> None:
    # 当前浏览器已经登录时，替换并删除原来的会话。
    old_token = request.cookies.get("productdesk_session")

    if old_token:
        delete_session(redis_client, old_token)

    response.set_cookie(
        key="productdesk_session",
        value=token,
        max_age=28800,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/api/v1",
    )

    # 认证响应包含敏感凭证，不允许缓存。
    response.headers["Cache-Control"] = "no-store"


# 验证邮箱验证码，并判断是否需要首次设置密码。
@router.post("/login/code", response_model=LoginResponse, summary="验证码登录")
def login_with_code(data: LoginRequest, request: Request, response: Response, session: Session = Depends(get_db)) -> LoginResponse:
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

    except login_code_service.LoginCodeInvalidError:
        raise HTTPException(status_code=400, detail="验证码错误或已失效") from None

    except auth_service.AccountUnavailableError:
        raise HTTPException(status_code=403, detail="账号当前无法登录") from None

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请重新获取验证码后重试") from None


# 完成首次设置密码，成功后创建正式登录会话。
@router.post("/password/setup", response_model=LoginResponse, summary="首次设置密码")
def setup_password(data: PasswordSetupRequest, request: Request, response: Response, session: Session = Depends(get_db)) -> LoginResponse:
    check_auth_origin(request)

    try:
        user_id = setup_service.complete_password_setup(
            session,
            redis_client,
            data.ticket,
            data.password.get_secret_value(),
        )

        token = auth_service.issue_login_session(session, redis_client, user_id)
        set_login_cookie(request, response, token)

        return LoginResponse(needs_password=False)

    except setup_service.PasswordSetupTicketError:
        raise HTTPException(status_code=400, detail="设置密码凭证已失效，请重新验证邮箱") from None

    except (setup_service.PasswordSetupNotAllowedError, auth_service.AccountUnavailableError):
        raise HTTPException(status_code=403, detail="账号当前状态不允许此操作，请重新登录") from None

    except ValueError:
        raise HTTPException(
            status_code=422,
            detail="密码须为 8～20 位，且至少包含一个英文字母或英文符号",
        ) from None

    except RedisError:
        raise HTTPException(status_code=503, detail="登录服务暂时不可用，请重新获取验证码后重试") from None
