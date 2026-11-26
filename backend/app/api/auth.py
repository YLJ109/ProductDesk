# APIRouter：定义认证模块的路由。
# HTTPException：将业务失败转换为 HTTP 错误响应。
# status：提供有名称的 HTTP 状态码常量。
from fastapi import APIRouter, HTTPException, status
from redis.exceptions import RedisError
from app.redis_client import redis_client
from app.schemas.auth import LoginCodeRequest, LoginCodeResponse
from app.services import login_codes as login_code_service
from app.services.mailer import MailDeliveryError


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