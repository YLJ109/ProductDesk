import logging
from uuid import UUID  # 编号类型

from sqlalchemy.orm import Session  # 数据库会话

from app.modules.knowledge.dispatch import enqueue_index_job, enqueue_parse_job
from app.modules.knowledge.exceptions import JobNotFoundError, JobRetryConflictError
from app.modules.knowledge.repositories import document as document_repository
from app.modules.knowledge.repositories import job as job_repository  # 任务数据库操作
from app.modules.knowledge.schemas.job import JobRead  # 任务响应结构
from app.modules.workspaces.services.workspace import (
    require_workspace_manager,
    require_workspace_member,  # 检查有效成员身份
)

logger = logging.getLogger(__name__)


def get_job(session: Session, *, workspace_id: UUID, job_id: UUID, user_id: UUID) -> JobRead:
    """检查空间和知识库权限，返回任务信息。"""
    membership = require_workspace_member(
        session, workspace_id=workspace_id, user_id=user_id
    )  # 已移除成员、外部用户不能访问
    job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)

    if job is None:
        raise JobNotFoundError("任务不存在或不可访问")

    knowledge_base = job_repository.get_job_knowledge_base(session, workspace_id=workspace_id, job_id=job_id)

    if knowledge_base is None:
        raise JobNotFoundError("任务不存在或不可访问")

    is_manager = membership.role in ("owner", "admin")  # 所有者和管理员可以查看内部知识库

    if knowledge_base.visibility == "managers" and not is_manager:
        raise JobNotFoundError("任务不存在或不可访问")  # 不向普通成员透露内部任务信息

    return JobRead.model_validate(job)  # 将数据库对象转换为接口响应结构


def retry_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, user_id: UUID) -> JobRead:
    """管理员重试失败的解析任务，事务提交后再发送队列消息。"""
    with session.begin():
        require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)

        job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)
        knowledge_base = job_repository.get_job_knowledge_base(session, workspace_id=workspace_id, job_id=job_id)

        if job is None or knowledge_base is None:
            raise JobNotFoundError("任务不存在或不可访问")

        if job.type != "parse_document" or job.status != "failed":
            raise JobRetryConflictError("只有失败的解析任务可以重试")

        requeued = job_repository.requeue_failed_parse_job(
            session, workspace_id=workspace_id, job_id=job_id, attempt=job.attempt
        )
        if not requeued:
            raise JobRetryConflictError("任务状态已变化，请刷新后重试")

        reset = document_repository.reset_failed_document_parse(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if not reset:
            raise JobRetryConflictError("文档版本当前不能重新解析")  # 同时回滚任务重新排队

        session.refresh(job)  # 重新读取更新后的任务字段
        result = JobRead.model_validate(job)

    try:
        enqueue_parse_job(workspace_id=workspace_id, job_id=job_id)  # 提交成功后发送
    except Exception:
        logger.exception("retry dispatch failed workspace_id=%s job_id=%s", workspace_id, job_id)
        # 保留 queued 状态，后续可使用补投脚本发送。

    return result


def get_parse_job_for_version(session: Session, *, workspace_id: UUID, version_id: UUID, user_id: UUID) -> JobRead:
    """根据文档版本定位解析任务，并复用任务访问权限检查。"""
    job = job_repository.get_parse_job_by_version(session, workspace_id=workspace_id, version_id=version_id)
    if job is None:
        raise JobNotFoundError("任务不存在或不可访问")

    return get_job(
        session,
        workspace_id=workspace_id,
        job_id=job.id,  # 从数据库取得任务编号
        user_id=user_id,  # 交给现有业务检查成员身份和知识库权限
    )


def get_index_job_for_version(session: Session, *, workspace_id: UUID, version_id: UUID, user_id: UUID) -> JobRead:
    """查询索引任务，复用已有访问权限检查。"""
    job = job_repository.get_index_job_by_version(session, workspace_id=workspace_id, version_id=version_id)
    if job is None:
        raise JobNotFoundError("索引任务不存在或不可访问")

    return get_job(session, workspace_id=workspace_id, job_id=job.id, user_id=user_id)


def retry_index_job(session: Session, *, workspace_id: UUID, job_id: UUID, user_id: UUID) -> JobRead:
    """管理员重试失败索引，保留原解析正文。"""
    with session.begin():
        require_workspace_manager(session, workspace_id=workspace_id, user_id=user_id)
        job = job_repository.get_job_by_id(session, workspace_id=workspace_id, job_id=job_id)
        knowledge_base = job_repository.get_job_knowledge_base(session, workspace_id=workspace_id, job_id=job_id)

        if job is None or knowledge_base is None:
            raise JobNotFoundError("任务不存在或不可访问")

        if job.type != "index_document" or job.status != "failed":
            raise JobRetryConflictError("只有失败的索引任务可以重试")

        requeued = job_repository.requeue_failed_index_job(
            session, workspace_id=workspace_id, job_id=job_id, attempt=job.attempt
        )
        if requeued is None:
            raise JobRetryConflictError("任务状态已变化，请刷新后重试")

        reset = document_repository.reset_failed_document_index(
            session, workspace_id=workspace_id, version_id=job.document_version_id
        )
        if not reset:
            raise JobRetryConflictError("文档版本当前不能重新索引")

        session.refresh(job)
        result = JobRead.model_validate(job)

    # 数据库提交成功后再通知 Worker。
    try:
        enqueue_index_job(workspace_id=workspace_id, job_id=job_id)
    except Exception:
        logger.exception("index retry dispatch failed workspace_id=%s job_id=%s", workspace_id, job_id)

    return result
