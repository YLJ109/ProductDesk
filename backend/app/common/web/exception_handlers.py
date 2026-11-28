"""业务异常与 HTTP 响应的映射；保留既有客户端契约。"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from app.modules.auth.exceptions import AccountUnavailableError
from app.common.exceptions.base import BusinessError
from app.integrations.exceptions import FileStorageError
from app.modules.auth.exceptions import HumanChallengeInvalidError
from app.modules.auth.exceptions import HumanChallengeRateLimitError
from app.modules.auth.exceptions import HumanVerificationRequiredError
from app.modules.workspaces.exceptions import InvitationEmailMismatchError
from app.modules.workspaces.exceptions import InvitationInvalidError
from app.modules.knowledge.exceptions import JobNotFoundError
from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError
from app.modules.auth.exceptions import LoginCodeCooldownError
from app.modules.auth.exceptions import LoginCodeInvalidError
from app.modules.auth.exceptions import LoginRequiredError
from app.integrations.exceptions import MailDeliveryError
from app.modules.auth.exceptions import PasswordLoginInvalidError
from app.modules.auth.exceptions import PasswordPolicyError
from app.modules.auth.exceptions import PasswordSetupNotAllowedError
from app.modules.auth.exceptions import PasswordSetupTicketError
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.exceptions import ProductSkuConflictError
from app.modules.products.exceptions import ProductVersionConflictError
from app.modules.knowledge.exceptions import UploadTooLargeError
from app.modules.knowledge.exceptions import UploadValidationError
from app.modules.workspaces.exceptions import WorkspaceMemberAlreadyExistsError
from app.modules.workspaces.exceptions import WorkspaceMemberNotFoundError
from app.modules.workspaces.exceptions import WorkspaceNotFoundError
from app.modules.workspaces.exceptions import WorkspaceOwnerProtectedError
from app.modules.workspaces.exceptions import WorkspacePermissionError
from app.core.config import get_settings


def authentication_error(request: Request, exc: Exception) -> JSONResponse:
    message = str(exc)
    rules = {
        HumanChallengeRateLimitError: (
            429,
            {"code": "human_rate_limited", "message": message},
            {"Retry-After": str(get_settings().human_rate_window_seconds)},
        ),
        HumanChallengeInvalidError: (400, {"code": "human_challenge_invalid", "message": message}, {}),
        RedisError: (503, "登录服务暂时不可用，请稍后重试", {}),
        LoginCodeCooldownError: (
            status.HTTP_429_TOO_MANY_REQUESTS,
            "验证码申请过于频繁，请稍后重试",
            {"Retry-After": str(get_settings().auth_code_cooldown_seconds)},
        ),
        MailDeliveryError: (status.HTTP_503_SERVICE_UNAVAILABLE, "验证码发送失败，请稍后重试", {}),
        LoginCodeInvalidError: (400, "验证码错误或已失效", {}),
        AccountUnavailableError: (403, "账号当前无法登录", {}),
        PasswordSetupTicketError: (400, "设置密码凭证已失效，请重新验证邮箱", {}),
        PasswordSetupNotAllowedError: (403, "账号当前状态不允许此操作，请重新登录", {}),
        PasswordPolicyError: (422, "密码须为 8～20 位，且至少包含一个英文字母或英文符号", {}),
        LoginRequiredError: (401, "未登录", {}),
        PasswordLoginInvalidError: (401, "邮箱或密码错误", {}),
        HumanVerificationRequiredError: (
            403,
            {"code": "human_verification_required", "message": "请完成人机验证后重试"},
            {},
        ),
    }
    overrides = {
        "invite_workspace_member": {
            MailDeliveryError: (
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
            AccountUnavailableError: (403, "账号当前状态不允许此操作，请重新登录", {}),
        },
        "logout": {RedisError: (503, "退出失败，请稍后重试", {})},
        "login_with_password": {AccountUnavailableError: (401, "邮箱或密码错误", {})},
        "request_password_reset_code": {RedisError: (503, "验证码服务暂时不可用，请稍后重试", {})},
        "reset_password": {
            RedisError: (503, "未能确认重置结果，请尝试使用新密码登录；如失败，请重新获取验证码", {}),
            LoginCodeInvalidError: (400, "重置验证码错误或已失效，请重新获取", {}),
            AccountUnavailableError: (403, "账号当前无法重置密码", {}),
        },
        "get_csrf_token": {LoginRequiredError: (401, "登录状态无效,请重新登录", {})},
    }
    route = request.scope.get("route")
    rules.update(overrides.get(getattr(route, "name", ""), {}))
    exception_type = next((cls for cls in type(exc).__mro__ if cls in rules))
    status_code, detail, headers = rules[exception_type]
    return JSONResponse(
        status_code=status_code, content={"detail": detail}, headers={"Cache-Control": "no-store", **headers}
    )


def product_error(request: Request, exc: BusinessError) -> JSONResponse:
    route = request.scope.get("route")
    endpoint = getattr(route, "name", "")
    if isinstance(exc, ProductNotFoundError):
        code, detail = (404, "产品不存在")
    elif isinstance(exc, ProductSkuConflictError):
        code, detail = (409, "产品 SKU 已存在" if endpoint == "create_product" else "产品编号已存在")
    else:
        code, detail = (409, str(exc) if endpoint == "archive_product" else "产品已被修改，请刷新后重新编辑")
    return JSONResponse(status_code=code, content={"detail": detail})


def register_exception_handlers(app: FastAPI) -> None:
    for exception in (
        HumanChallengeRateLimitError,
        HumanChallengeInvalidError,
        RedisError,
        LoginCodeCooldownError,
        MailDeliveryError,
        LoginCodeInvalidError,
        AccountUnavailableError,
        PasswordSetupTicketError,
        PasswordSetupNotAllowedError,
        PasswordPolicyError,
        LoginRequiredError,
        PasswordLoginInvalidError,
        HumanVerificationRequiredError,

    ):
        app.add_exception_handler(exception, authentication_error)
    for exception in (ProductNotFoundError, ProductSkuConflictError, ProductVersionConflictError):
        app.add_exception_handler(exception, product_error)

    # 以下两行与 for 对齐，不放进循环。
    app.add_exception_handler(WorkspaceNotFoundError, workspace_error)
    app.add_exception_handler(WorkspacePermissionError, workspace_error)
    app.add_exception_handler(InvitationInvalidError, invitation_error)
    app.add_exception_handler(InvitationEmailMismatchError, invitation_error)
    app.add_exception_handler(WorkspaceMemberAlreadyExistsError, invitation_error)
    app.add_exception_handler(WorkspaceMemberNotFoundError, workspace_error)
    app.add_exception_handler(WorkspaceOwnerProtectedError, workspace_error)
    app.add_exception_handler(KnowledgeBaseNotFoundError, document_error)
    app.add_exception_handler(UploadValidationError, document_error)
    app.add_exception_handler(UploadTooLargeError, document_error)
    app.add_exception_handler(FileStorageError, document_error)
    app.add_exception_handler(JobNotFoundError, job_error)


def workspace_error(request: Request, exc: BusinessError) -> JSONResponse:
    """将空间与成员管理异常转换为 HTTP 响应。"""

    if isinstance(exc, WorkspaceNotFoundError):
        code = 404
        detail = "工作空间不存在或不可访问"
    elif isinstance(exc, WorkspaceMemberNotFoundError):
        code = 404
        detail = "目标成员不存在或已被移除"
    elif isinstance(exc, WorkspaceOwnerProtectedError):
        code = 403
        detail = "不能移除空间所有者或修改其角色"
    else:
        code = 403
        detail = str(exc)  # 展示业务层给出的权限提示，例如“只有所有者可以修改角色”

    return JSONResponse(status_code=code, content={"detail": detail})

def invitation_error(request: Request, exc: BusinessError) -> JSONResponse:
    """将邀请业务异常转换成页面可识别的响应。"""

    if isinstance(exc, InvitationEmailMismatchError):
        code = 403
        detail = "请使用受邀邮箱登录后接受邀请"
    elif isinstance(exc, WorkspaceMemberAlreadyExistsError):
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

def document_error(request: Request, exc: BusinessError) -> JSONResponse:
    """将知识库与上传异常转换为 HTTP 响应。"""

    if isinstance(exc, KnowledgeBaseNotFoundError):
        code = 404
        detail = "知识库不存在或不可访问"
    elif isinstance(exc, UploadTooLargeError):
        code = 413
        detail = str(exc)
    elif isinstance(exc, UploadValidationError):
        code = 400
        detail = str(exc)
    else:
        code = 503
        detail = "文件存储服务暂时不可用，请稍后重试"

    return JSONResponse(
        status_code=code,
        content={"detail": detail},
        headers={"Cache-Control": "no-store"},
    )

def job_error(request: Request, exc: JobNotFoundError) -> JSONResponse:
    """将不可访问的任务统一转换为 404 响应。"""
    return JSONResponse(status_code=404, content={"detail": "任务不存在或不可访问"}, headers={"Cache-Control": "no-store"})