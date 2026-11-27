"""业务异常与 HTTP 响应的映射；保留既有客户端契约。"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from app import exceptions as errors
from app.core.config import get_settings


def authentication_error(request: Request, exc: Exception) -> JSONResponse:
    message = str(exc)
    rules = {
        errors.HumanChallengeRateLimitError: (
            429,
            {"code": "human_rate_limited", "message": message},
            {"Retry-After": str(get_settings().human_rate_window_seconds)},
        ),
        errors.HumanChallengeInvalidError: (400, {"code": "human_challenge_invalid", "message": message}, {}),
        RedisError: (503, "登录服务暂时不可用，请稍后重试", {}),
        errors.LoginCodeCooldownError: (
            status.HTTP_429_TOO_MANY_REQUESTS,
            "验证码申请过于频繁，请稍后重试",
            {"Retry-After": str(get_settings().auth_code_cooldown_seconds)},
        ),
        errors.MailDeliveryError: (status.HTTP_503_SERVICE_UNAVAILABLE, "验证码发送失败，请稍后重试", {}),
        errors.LoginCodeInvalidError: (400, "验证码错误或已失效", {}),
        errors.AccountUnavailableError: (403, "账号当前无法登录", {}),
        errors.PasswordSetupTicketError: (400, "设置密码凭证已失效，请重新验证邮箱", {}),
        errors.PasswordSetupNotAllowedError: (403, "账号当前状态不允许此操作，请重新登录", {}),
        errors.PasswordPolicyError: (422, "密码须为 8～20 位，且至少包含一个英文字母或英文符号", {}),
        errors.LoginRequiredError: (401, "未登录", {}),
        errors.PasswordLoginInvalidError: (401, "邮箱或密码错误", {}),
        errors.HumanVerificationRequiredError: (
            403,
            {"code": "human_verification_required", "message": "请完成人机验证后重试"},
            {},
        ),
    }
    overrides = {
        "invite_workspace_member": {
            errors.MailDeliveryError: (
                503,
                "邀请已保存，但邮件投递未能确认，请先检查收件箱或垃圾邮件，再决定是否重新邀请",
                {},
            ),
        },
        "create_human_challenge": {RedisError: (503, "验证服务暂时不可用，请稍后重试", {})},
        "verify_human_challenge": {RedisError: (503, "验证服务暂时不可用，请稍后重试", {})},
        "request_login_code": {
            RedisError: (status.HTTP_503_SERVICE_UNAVAILABLE, "验证码服务暂时不可用，请稍后重试", {})
        },
        "login_with_code": {RedisError: (503, "登录服务暂时不可用，请重新获取验证码后重试", {})},
        "setup_password": {
            RedisError: (503, "登录服务暂时不可用，请重新获取验证码后重试", {}),
            errors.AccountUnavailableError: (403, "账号当前状态不允许此操作，请重新登录", {}),
        },
        "logout": {RedisError: (503, "退出失败，请稍后重试", {})},
        "login_with_password": {errors.AccountUnavailableError: (401, "邮箱或密码错误", {})},
        "request_password_reset_code": {RedisError: (503, "验证码服务暂时不可用，请稍后重试", {})},
        "reset_password": {
            RedisError: (503, "未能确认重置结果，请尝试使用新密码登录；如失败，请重新获取验证码", {}),
            errors.LoginCodeInvalidError: (400, "重置验证码错误或已失效，请重新获取", {}),
            errors.AccountUnavailableError: (403, "账号当前无法重置密码", {}),
        },
        "get_csrf_token": {errors.LoginRequiredError: (401, "登录状态无效,请重新登录", {})},
    }
    route = request.scope.get("route")
    rules.update(overrides.get(getattr(route, "name", ""), {}))
    exception_type = next((cls for cls in type(exc).__mro__ if cls in rules))
    status_code, detail, headers = rules[exception_type]
    return JSONResponse(
        status_code=status_code, content={"detail": detail}, headers={"Cache-Control": "no-store", **headers}
    )


def product_error(request: Request, exc: errors.BusinessError) -> JSONResponse:
    route = request.scope.get("route")
    endpoint = getattr(route, "name", "")
    if isinstance(exc, errors.ProductNotFoundError):
        code, detail = (404, "产品不存在")
    elif isinstance(exc, errors.ProductSkuConflictError):
        code, detail = (409, "产品 SKU 已存在" if endpoint == "create_product" else "产品编号已存在")
    else:
        code, detail = (409, str(exc) if endpoint == "archive_product" else "产品已被修改，请刷新后重新编辑")
    return JSONResponse(status_code=code, content={"detail": detail})


def register_exception_handlers(app: FastAPI) -> None:
    for exception in (
        errors.HumanChallengeRateLimitError,
        errors.HumanChallengeInvalidError,
        RedisError,
        errors.LoginCodeCooldownError,
        errors.MailDeliveryError,
        errors.LoginCodeInvalidError,
        errors.AccountUnavailableError,
        errors.PasswordSetupTicketError,
        errors.PasswordSetupNotAllowedError,
        errors.PasswordPolicyError,
        errors.LoginRequiredError,
        errors.PasswordLoginInvalidError,
        errors.HumanVerificationRequiredError,

    ):
        app.add_exception_handler(exception, authentication_error)
    for exception in (errors.ProductNotFoundError, errors.ProductSkuConflictError, errors.ProductVersionConflictError):
        app.add_exception_handler(exception, product_error)

    # 以下两行与 for 对齐，不放进循环。
    app.add_exception_handler(errors.WorkspaceNotFoundError, workspace_error)
    app.add_exception_handler(errors.WorkspacePermissionError, workspace_error)
    app.add_exception_handler(errors.InvitationInvalidError, invitation_error)
    app.add_exception_handler(errors.InvitationEmailMismatchError, invitation_error)
    app.add_exception_handler(errors.WorkspaceMemberAlreadyExistsError, invitation_error)
    app.add_exception_handler(errors.WorkspaceMemberNotFoundError, workspace_error)
    app.add_exception_handler(errors.WorkspaceOwnerProtectedError, workspace_error)


def workspace_error(request: Request, exc: errors.BusinessError) -> JSONResponse:
    """将空间与成员管理异常转换为 HTTP 响应。"""

    if isinstance(exc, errors.WorkspaceNotFoundError):
        code = 404
        detail = "工作空间不存在或不可访问"
    elif isinstance(exc, errors.WorkspaceMemberNotFoundError):
        code = 404
        detail = "目标成员不存在或已被移除"
    elif isinstance(exc, errors.WorkspaceOwnerProtectedError):
        code = 403
        detail = "不能移除空间所有者或修改其角色"
    else:
        code = 403
        detail = str(exc)  # 展示业务层给出的权限提示，例如“只有所有者可以修改角色”

    return JSONResponse(status_code=code, content={"detail": detail})

def invitation_error(request: Request, exc: errors.BusinessError) -> JSONResponse:
    """将邀请业务异常转换成页面可识别的响应。"""

    if isinstance(exc, errors.InvitationEmailMismatchError):
        code = 403
        detail = "请使用受邀邮箱登录后接受邀请"
    elif isinstance(exc, errors.WorkspaceMemberAlreadyExistsError):
        code = 409
        detail = "该用户已经是空间成员"
    else:
        code = 400
        detail = "邀请已失效，请联系管理员重新邀请"

    return JSONResponse(
        status_code=code,
        content={"detail": detail},
        headers={"Cache-Control": "no-store"},
    )
