from typing import Annotated  # 为参数声明依赖
from uuid import UUID  # 编号类型

from fastapi import APIRouter, Depends, Response  # 路由、依赖注入、响应对象

from app.common.web.dependencies import SessionDep, require_current_user
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.knowledge.schemas.job import JobRead
from app.modules.knowledge.services import job as job_service

CurrentUserDep = Annotated[CurrentUserResponse, Depends(require_current_user)]  # 获取当前登录用户

router = APIRouter(prefix="/workspaces/{workspace_id}/jobs", tags=["任务"])


@router.get("/{job_id}", response_model=JobRead, summary="查询任务状态")
def get_job(
    workspace_id: UUID, job_id: UUID, session: SessionDep, current_user: CurrentUserDep, response: Response
) -> JobRead:
    response.headers["Cache-Control"] = "no-store"  # 禁止缓存，避免展示旧进度
    return job_service.get_job(session, workspace_id=workspace_id, job_id=job_id, user_id=current_user.id)


@router.post("/{job_id}/retry", response_model=JobRead, status_code=202, summary="重试失败的解析任务")
def retry_parse_job(
    workspace_id: UUID, job_id: UUID, session: SessionDep, current_user: CurrentUserDep, response: Response
) -> JobRead:
    response.headers["Cache-Control"] = "no-store"  # 不缓存重试响应
    return job_service.retry_parse_job(
        session,
        workspace_id=workspace_id,
        job_id=job_id,
        user_id=current_user.id,  # 使用当前登录用户，权限由业务层检查
    )


@router.get("/by-version/{version_id}", response_model=JobRead, summary="查询文档版本的解析任务")
def get_parse_job_for_version(
    workspace_id: UUID, version_id: UUID, session: SessionDep, current_user: CurrentUserDep, response: Response
) -> JobRead:
    response.headers["Cache-Control"] = "no-store"  # 每次获取最新任务状态
    return job_service.get_parse_job_for_version(
        session, workspace_id=workspace_id, version_id=version_id, user_id=current_user.id
    )

@router.get("/by-version/{version_id}/index", response_model=JobRead, summary="查询文档版本的索引任务")
def get_index_job_for_version(
    workspace_id: UUID, version_id: UUID, session: SessionDep, current_user: CurrentUserDep, response: Response
) -> JobRead:
    response.headers["Cache-Control"] = "no-store"
    return job_service.get_index_job_for_version(
        session, workspace_id=workspace_id, version_id=version_id, user_id=current_user.id
    )


@router.post("/{job_id}/retry-index", response_model=JobRead, status_code=202, summary="重试失败的索引任务")
def retry_index_job(
    workspace_id: UUID, job_id: UUID, session: SessionDep, current_user: CurrentUserDep, response: Response
) -> JobRead:
    response.headers["Cache-Control"] = "no-store"
    return job_service.retry_index_job(
        session, workspace_id=workspace_id, job_id=job_id, user_id=current_user.id
    )