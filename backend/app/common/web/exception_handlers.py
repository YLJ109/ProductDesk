"""业务异常与 HTTP 响应的映射；保留既有客户端契约。"""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from app.common.exceptions.base import BusinessError
from app.core.config import get_settings
from app.integrations.exceptions import FileStorageError, MailDeliveryError
from app.modules.agent.exceptions import (
    AgentError,
    AgentLimitError,
    AgentRunConflictError,
    AgentRunNotFoundError,
    AgentUnavailableError,
)
from app.modules.auth.exceptions import (
    AccountUnavailableError,
    HumanChallengeInvalidError,
    HumanChallengeRateLimitError,
    HumanVerificationRequiredError,
    LoginCodeCooldownError,
    LoginCodeInvalidError,
    LoginRequiredError,
    PasswordLoginInvalidError,
    PasswordPolicyError,
    PasswordSetupNotAllowedError,
    PasswordSetupTicketError,
)
from app.modules.conversations.exceptions import ConversationNotFoundError
from app.modules.knowledge.exceptions import (
    DocumentNotFoundError,
    DocumentPreviewNotReadyError,
    JobNotFoundError,
    JobRetryConflictError,
    KnowledgeBaseNotFoundError,
    UploadTooLargeError,
    UploadValidationError,
)
from app.modules.products.exceptions import ProductNotFoundError, ProductSkuConflictError, ProductVersionConflictError
from app.modules.tickets.exceptions import TicketDraftConflictError, TicketDraftNotFoundError
from app.modules.workspaces.exceptions import (
    InvitationEmailMismatchError,
    InvitationInvalidError,
    WorkspaceMemberAlreadyExistsError,
    WorkspaceMemberNotFoundError,
    WorkspaceNotFoundError,
    WorkspaceOwnerProtectedError,
    WorkspacePermissionError,
)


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
        "invitation": {
            MailDeliveryError: (503, "邀请已保存，但邮件投递未能确认，请先检查收件箱或垃圾邮件，再决定是否重新邀请", {})
        },
        "human/challenge": {RedisError: (503, "验证服务暂时不可用，请稍后重试", {})},
        "human/verify": {RedisError: (503, "验证服务暂时不可用，请稍后重试", {})},
        "code": {RedisError: (status.HTTP_503_SERVICE_UNAVAILABLE, "验证码服务暂时不可用，请稍后重试", {})},
        "login/code": {RedisError: (503, "登录服务暂时不可用，请重新获取验证码后重试", {})},
        "password/setup": {
            RedisError: (503, "登录服务暂时不可用，请重新获取验证码后重试", {}),
            AccountUnavailableError: (403, "账号当前状态不允许此操作，请重新登录", {}),
        },
        "session": {RedisError: (503, "退出失败，请稍后重试", {})},
        "login/password": {AccountUnavailableError: (401, "邮箱或密码错误", {})},
        "password/reset/code": {RedisError: (503, "验证码服务暂时不可用，请稍后重试", {})},
        "password/reset": {
            RedisError: (503, "未能确认重置结果，请尝试使用新密码登录；如失败，请重新获取验证码", {}),
            LoginCodeInvalidError: (400, "重置验证码错误或已失效，请重新获取", {}),
            AccountUnavailableError: (403, "账号当前无法重置密码", {}),
        },
        "csrf": {LoginRequiredError: (401, "登录状态无效,请重新登录", {})},
    }
    # 响应语义绑定公开 HTTP 操作，不依赖 Python 函数名称。
    path = request.url.path.rstrip("/")
    context = path.split("/auth/", 1)[1] if "/auth/" in path else ""
    if request.method == "POST" and path.endswith("/members"):
        context = "invitation"
    rules.update(overrides.get(context, {}))
    exception_type = next((cls for cls in type(exc).__mro__ if cls in rules))
    status_code, detail, headers = rules[exception_type]
    return JSONResponse(
        status_code=status_code, content={"detail": detail}, headers={"Cache-Control": "no-store", **headers}
    )


def product_error(request: Request, exc: BusinessError) -> JSONResponse:
    is_archive = request.url.path.rstrip("/").endswith("/archive")
    if isinstance(exc, ProductNotFoundError):
        code, detail = (404, "产品不存在")
    elif isinstance(exc, ProductSkuConflictError):
        code, detail = (409, "产品 SKU 已存在" if request.method == "POST" and not is_archive else "产品编号已存在")
    else:
        code, detail = (409, str(exc) if is_archive else "产品已被修改，请刷新后重新编辑")
    return JSONResponse(status_code=code, content={"detail": detail})


def register_exception_handlers(app: FastAPI) -> None:
    """按业务分组注册异常，HTTP 响应由对应处理函数生成。"""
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

    for exception in (
        WorkspaceNotFoundError,
        WorkspacePermissionError,
        WorkspaceMemberNotFoundError,
        WorkspaceOwnerProtectedError,
    ):
        app.add_exception_handler(exception, workspace_error)
    for exception in (InvitationInvalidError, InvitationEmailMismatchError, WorkspaceMemberAlreadyExistsError):
        app.add_exception_handler(exception, invitation_error)
    for exception in (
        KnowledgeBaseNotFoundError,
        DocumentNotFoundError,
        DocumentPreviewNotReadyError,
        UploadValidationError,
        UploadTooLargeError,
        FileStorageError,
    ):
        app.add_exception_handler(exception, document_error)
    app.add_exception_handler(JobNotFoundError, job_error)
    app.add_exception_handler(JobRetryConflictError, job_retry_error)
    app.add_exception_handler(AgentError, agent_error)
    app.add_exception_handler(AgentRunNotFoundError, agent_run_error)
    app.add_exception_handler(AgentRunConflictError, agent_run_error)
    app.add_exception_handler(ConversationNotFoundError, conversation_error)
    app.add_exception_handler(TicketDraftNotFoundError, ticket_draft_error)
    app.add_exception_handler(TicketDraftConflictError, ticket_draft_error)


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

    return JSONResponse(status_code=code, content={"detail": detail}, headers={"Cache-Control": "no-store"})


def document_error(request: Request, exc: BusinessError) -> JSONResponse:
    """将知识库与上传异常转换为 HTTP 响应。"""

    if isinstance(exc, KnowledgeBaseNotFoundError):
        code = 404
        detail = "知识库不存在或不可访问"
    elif isinstance(exc, DocumentNotFoundError):
        code = 404
        detail = "文档或版本不存在或不可访问"
    elif isinstance(exc, DocumentPreviewNotReadyError):
        code = 409
        detail = "当前版本尚无可预览的解析结果"
    elif isinstance(exc, UploadTooLargeError):
        code = 413
        detail = str(exc)
    elif isinstance(exc, UploadValidationError):
        code = 400
        detail = str(exc)
    else:
        code = 503
        detail = "文件存储服务暂时不可用，请稍后重试"

    return JSONResponse(status_code=code, content={"detail": detail}, headers={"Cache-Control": "no-store"})


def job_error(request: Request, exc: JobNotFoundError) -> JSONResponse:
    """将不可访问的任务统一转换为 404 响应。"""
    return JSONResponse(
        status_code=404, content={"detail": "任务不存在或不可访问"}, headers={"Cache-Control": "no-store"}
    )


def job_retry_error(request: Request, exc: JobRetryConflictError) -> JSONResponse:
    """将重试状态冲突转换为禁止缓存的 409。"""
    return JSONResponse(status_code=409, content={"detail": str(exc)}, headers={"Cache-Control": "no-store"})


def agent_error(request: Request, exc: AgentError) -> JSONResponse:
    """将 Agent 异常转换为安全的错误响应。"""
    if isinstance(exc, AgentUnavailableError):
        code = 503
    elif isinstance(exc, AgentLimitError):
        code = 422
    else:
        code = 502

    return JSONResponse(status_code=code, content={"detail": str(exc)}, headers={"Cache-Control": "no-store"})


def conversation_error(request: Request, exc: ConversationNotFoundError) -> JSONResponse:
    """不存在和无权访问使用相同提示，避免泄露他人的对话信息。"""
    return JSONResponse(
        status_code=404, content={"detail": "对话不存在或不可访问"}, headers={"Cache-Control": "no-store"}
    )


def ticket_draft_error(request: Request, exc: BusinessError) -> JSONResponse:
    """草稿不可访问返回 404；过期、版本或状态冲突返回 409。"""
    if isinstance(exc, TicketDraftNotFoundError):
        code = 404
        detail = "草稿不存在或不可访问"
    else:
        code = 409
        detail = str(exc)

    return JSONResponse(status_code=code, content={"detail": detail}, headers={"Cache-Control": "no-store"})


def agent_run_error(request: Request, exc: BusinessError) -> JSONResponse:
    """执行不存在返回 404，状态或版本冲突返回 409。"""
    code = 404 if isinstance(exc, AgentRunNotFoundError) else 409
    detail = "执行不存在或不可访问" if code == 404 else str(exc)
    return JSONResponse(status_code=code, content={"detail": detail}, headers={"Cache-Control": "no-store"})
