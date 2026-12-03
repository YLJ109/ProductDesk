"""平台管理 HTTP 入口；查询和写业务由模块内部负责。"""

import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response

from app.common.web.dependencies import CurrentUserDep, RedisDep, SessionDep
from app.modules.platform import model_config, service
from app.modules.platform.dependencies import PlatformAdminDep
from app.modules.platform.schemas import (
    ModelConfigurationRead,
    ModelConfigurationWrite,
    ModelConnectionResult,
    ModelConnectionTest,
    PlatformAuditListResponse,
    PlatformOverviewResponse,
    PlatformTaskListResponse,
    PlatformUserListResponse,
    PlatformUserResponse,
    PlatformWorkspaceListResponse,
    UserStatusRequest,
)
from app.modules.platform.service import change_user_status

router = APIRouter(prefix="/platform", tags=["平台管理"])


@router.get("/overview", response_model=PlatformOverviewResponse)
def get_platform_overview(
    response: Response, session: SessionDep, administrator: PlatformAdminDep
) -> PlatformOverviewResponse:
    """平台管理员查看账号数量，响应不允许缓存。"""
    response.headers["Cache-Control"] = "no-store"
    return service.get_platform_overview(session)


@router.get("/users", response_model=PlatformUserListResponse)
def list_platform_users(
    response: Response,
    session: SessionDep,
    administrator: PlatformAdminDep,
    q: str = Query("", max_length=100),
    status: str = Query("", max_length=40),
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PlatformUserListResponse:
    """分页查看账号管理信息，不读取空间资料正文。"""
    response.headers["Cache-Control"] = "no-store"
    return service.list_platform_users(
        session, page, page_size, **({"q": q} if q else {}), **({"status": status} if status else {})
    )


@router.patch("/users/{user_id}/status", response_model=PlatformUserResponse)
def update_platform_user_status(
    user_id: UUID, payload: UserStatusRequest, response: Response, session: SessionDep, current_user: CurrentUserDep
) -> PlatformUserResponse:
    """复用登录及 CSRF 校验，写事务内再次检查管理员身份。"""
    response.headers["Cache-Control"] = "no-store"
    try:
        user = change_user_status(
            session,
            current_user.id,
            user_id,
            status=payload.status,
            expected_version=payload.expected_version,
            reason=payload.reason,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from None
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None

    return PlatformUserResponse.model_validate(user)


@router.get("/workspaces", response_model=PlatformWorkspaceListResponse)
def list_platform_workspaces(
    response: Response,
    session: SessionDep,
    administrator: PlatformAdminDep,
    q: str = Query("", max_length=100),
    status: str = Query("", max_length=40),
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PlatformWorkspaceListResponse:
    """查询未删除空间，不绕过租户权限读取业务内容。"""
    response.headers["Cache-Control"] = "no-store"
    return service.list_platform_workspaces(
        session, page, page_size, **({"q": q} if q else {}), **({"status": status} if status else {})
    )


@router.get("/tasks", response_model=PlatformTaskListResponse)
def list_platform_tasks(
    response: Response,
    session: SessionDep,
    administrator: PlatformAdminDep,
    kind: Literal["document", "agent"] = "document",
    q: str = Query("", max_length=100),
    status: str = Query("", max_length=40),
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PlatformTaskListResponse:
    """读取已持久化的任务状态，不推测实时服务健康。"""
    response.headers["Cache-Control"] = "no-store"
    return service.list_platform_tasks(
        session, page, page_size, kind, **({"q": q} if q else {}), **({"status": status} if status else {})
    )


@router.get("/audits", response_model=PlatformAuditListResponse)
def list_platform_audits(
    response: Response,
    session: SessionDep,
    administrator: PlatformAdminDep,
    q: str = Query("", max_length=100),
    status: str = Query("", max_length=40),
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PlatformAuditListResponse:
    """仅平台管理员可查询审计，不提供修改或删除接口。"""
    response.headers["Cache-Control"] = "no-store"
    return service.list_platform_audits(
        session, page, page_size, **({"q": q} if q else {}), **({"status": status} if status else {})
    )


@router.get("/model-config", response_model=ModelConfigurationRead)
def read_model_configuration(response: Response, session: SessionDep, administrator: PlatformAdminDep):
    """配置只向平台管理员开放，凭据不回显。"""
    response.headers["Cache-Control"] = "no-store"
    try:
        return model_config.read_configuration(session)
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from None


@router.put("/model-config", response_model=ModelConfigurationRead)
def write_model_configuration(
    payload: ModelConfigurationWrite, response: Response, session: SessionDep, current_user: CurrentUserDep
):
    """写事务内重新鉴权，保留会话、来源与 CSRF 校验。"""
    response.headers["Cache-Control"] = "no-store"
    try:
        return model_config.save_configuration(session, current_user.id, payload)
    except PermissionError as exc:
        raise HTTPException(403, str(exc)) from None
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.post("/model-config/test", response_model=ModelConnectionResult)
def test_model_configuration(
    payload: ModelConnectionTest,
    response: Response,
    session: SessionDep,
    administrator: PlatformAdminDep,
    client: RedisDep,
):
    """连接测试也需防伪校验；每个管理员五秒最多一次。"""
    response.headers["Cache-Control"] = "no-store"
    try:
        accepted = client.set(f"model-config:test:{administrator.id}", "1", nx=True, ex=5)
    except Exception:
        raise HTTPException(503, "连接测试限流服务暂不可用") from None
    if not accepted:
        raise HTTPException(429, "请等待五秒后再测试")
    try:
        runtime = model_config.prepare_test(session, payload)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return asyncio.run(model_config.test_connection(runtime))
