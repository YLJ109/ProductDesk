import logging
from datetime import datetime  # 带时区的查询截止时间
from uuid import UUID

from sqlalchemy import func, select, update  # 数据库时间、查询、更新
from sqlalchemy.orm import Session

from app.modules.knowledge.models.document import Document  # 文档表
from app.modules.knowledge.models.document_version import DocumentVersion  # 文档版本表
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase  # 知识库表
from app.modules.workspaces.models.workspace import Workspace  # 检查空间是否有效

logger = logging.getLogger(__name__)


def create_parse_job(session: Session, *, workspace_id: UUID, document_version_id: UUID) -> Job:
    job = Job(workspace_id=workspace_id, document_version_id=document_version_id, type="parse_document")
    session.add(job)
    session.flush()
    return job


def get_job_by_id(session: Session, *, workspace_id: UUID, job_id: UUID) -> Job | None:
    statement = select(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 分别匹配任务编号和空间编号
    return session.scalar(statement)  # 查不到时返回 None


def get_job_knowledge_base(session: Session, *, workspace_id: UUID, job_id: UUID) -> KnowledgeBase | None:
    """查询任务所属的知识库，排除跨空间记录和已删除文档。"""
    statement = select(KnowledgeBase).select_from(Job)  # 从任务出发，查询所属知识库
    statement = statement.join(DocumentVersion, DocumentVersion.id == Job.document_version_id)  # 任务关联版本
    statement = statement.join(Document, Document.id == DocumentVersion.document_id)  # 版本关联文档
    statement = statement.join(KnowledgeBase, KnowledgeBase.id == Document.knowledge_base_id)  # 文档关联知识库
    statement = statement.where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和空间
    statement = statement.where(
        Document.workspace_id == workspace_id, KnowledgeBase.workspace_id == workspace_id
    )  # 关联记录也必须属于当前空间
    statement = statement.where(Document.deleted_at.is_(None))  # 已删除文档的任务不再对外展示
    return session.scalar(statement)  # 找不到有效关联时返回 None


def heartbeat_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, progress: int) -> bool:
    if not 0 <= progress <= 99:
        raise ValueError("执行中的进度必须为 0～99")
    statement = update(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和所属空间
    statement = statement.where(
        Job.type == "parse_document", Job.status == "running", Job.attempt == attempt
    )  # 只更新当前尝试的任务
    statement = statement.values(
        heartbeat_at=func.now(), progress=func.greatest(Job.progress, progress)
    )  # 更新心跳和进度
    statement = statement.returning(Job)  # 返回本次成功更新的任务
    return session.scalar(statement) is not None


def succeed_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> bool:
    """将当前执行轮次标记为成功，事务由业务层提交。"""
    statement = update(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和空间
    statement = statement.where(
        Job.type == "parse_document", Job.status == "running", Job.attempt == attempt
    )  # 只允许当前执行者完成任务
    statement = statement.values(
        status="succeeded", progress=100, error_code=None, heartbeat_at=func.now()
    )  # 完成后进度为 100
    statement = statement.returning(Job.id)
    return session.scalar(statement) is not None  # 返回是否成功更新


def fail_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, error_code: str) -> bool:
    """将当前执行轮次标记为失败，保留失败前的进度。"""
    if not error_code or len(error_code) > 100:
        raise ValueError("错误标识长度必须为 1～100")

    statement = update(Job).where(Job.id == job_id, Job.workspace_id == workspace_id)  # 限定任务和空间
    statement = statement.where(
        Job.type == "parse_document", Job.status == "running", Job.attempt == attempt
    )  # 旧执行者不能覆盖新结果
    statement = statement.values(
        status="failed", error_code=error_code, heartbeat_at=func.now()
    )  # 失败时不把进度改成 100
    statement = statement.returning(Job.id)
    return session.scalar(statement) is not None  # 返回是否成功更新


def list_queued_parse_jobs(session: Session, *, cutoff: datetime, limit: int = 100) -> list[Job]:
    """供内部补投使用，查询指定时间之前仍在排队的有效解析任务。"""
    if cutoff.utcoffset() is None:
        raise ValueError("截止时间必须包含时区")

    if not 1 <= limit <= 500:
        raise ValueError("每批任务数量必须为 1～500")

    statement = select(Job).join(DocumentVersion, DocumentVersion.id == Job.document_version_id)  # 任务关联文档版本
    statement = statement.join(Document, Document.id == DocumentVersion.document_id)
    statement = statement.join(Workspace, Workspace.id == Job.workspace_id)
    statement = statement.where(
        Job.type == "parse_document",  # 仅处理文档解析任务
        Job.status == "queued",  # 不处理运行中或失败任务
        Job.updated_at <= cutoff,  # 给首次发送和用户重试都留出消费时间
        Document.workspace_id == Job.workspace_id,  # 文档与任务必须属于同一空间
        Document.deleted_at.is_(None),  # 排除已删除文档
        DocumentVersion.status == "uploaded",  # 版本尚未开始解析
        DocumentVersion.parsed_object_key.is_(None),  # 尚未保存解析结果
        Workspace.status == "active",  # 排除已归档空间
    )
    statement = statement.order_by(Job.created_at.asc(), Job.id.asc()).limit(limit)
    return list(session.scalars(statement).all())  # 优先返回等待最久的任务


def list_stale_parse_jobs(session: Session, *, cutoff: datetime, limit: int = 100) -> list[Job]:
    """查询长时间未报告心跳的解析任务，仅返回候选，不修改状态。"""
    if cutoff.utcoffset() is None:
        raise ValueError("截止时间必须包含时区")

    if not 1 <= limit <= 500:
        raise ValueError("每批任务数量必须为 1～500")

    last_seen = func.coalesce(Job.heartbeat_at, Job.updated_at)  # 无心跳时使用最后更新时间
    statement = select(Job).join(DocumentVersion, DocumentVersion.id == Job.document_version_id)
    statement = statement.join(Document, Document.id == DocumentVersion.document_id)
    statement = statement.join(Workspace, Workspace.id == Job.workspace_id)
    statement = statement.where(
        Job.type == "parse_document",  # 只处理解析任务
        Job.status == "running",  # 只检查执行中的任务
        last_seen <= cutoff,  # 最近活动时间早于截止时间
        Document.workspace_id == Job.workspace_id,  # 校验空间归属
        Document.deleted_at.is_(None),  # 排除已删除文档
        DocumentVersion.status == "parsing",  # 版本仍处于解析阶段
        DocumentVersion.parsed_object_key.is_(None),  # 尚未关联解析产物
        Workspace.status == "active",  # 空间仍然启用
    )
    statement = statement.order_by(last_seen.asc(), Job.id.asc()).limit(limit)
    return list(session.scalars(statement).all())


def fail_stale_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int, cutoff: datetime) -> bool:
    """仅将仍然超时的当前执行轮次标为失败，不提交事务。"""
    if cutoff.utcoffset() is None:
        raise ValueError("截止时间必须包含时区")

    last_seen = func.coalesce(Job.heartbeat_at, Job.updated_at)  # 优先使用心跳时间
    statement = update(Job).where(
        Job.id == job_id,  # 指定任务
        Job.workspace_id == workspace_id,  # 限定所属空间
        Job.type == "parse_document",  # 仅处理解析任务
        Job.status == "running",  # 已结束的任务不再修改
        Job.attempt == attempt,  # 只处理扫描时看到的执行轮次
        last_seen <= cutoff,  # 更新时再次确认没有恢复心跳
    )
    statement = statement.values(
        status="failed",
        error_code="parse_timeout",  # 固定错误标识，表示心跳超时
    )
    statement = statement.returning(Job.id)
    return session.scalar(statement) is not None  # 更新成功为 True，否则为 False


def requeue_failed_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> bool:
    """将仍处于指定失败轮次的解析任务重新排队，不提交事务。"""
    statement = update(Job).where(
        Job.id == job_id,  # 指定任务
        Job.workspace_id == workspace_id,  # 限定所属空间
        Job.type == "parse_document",  # 只允许重试解析任务
        Job.status == "failed",  # 执行中或已完成的任务不能重试
        Job.attempt == attempt,  # 防止重复请求修改已经变化的任务
    )
    statement = statement.values(
        status="queued",  # 重新等待 Worker 领取
        progress=0,  # 清空上次进度
        error_code=None,  # 清空上次错误
        heartbeat_at=None,  # 清空上次执行的心跳
    )
    statement = statement.returning(Job.id)
    return session.scalar(statement) is not None


def get_parse_job_by_version(session: Session, *, workspace_id: UUID, version_id: UUID) -> Job | None:
    """查询指定空间、指定文档版本的解析任务。"""
    statement = select(Job).where(
        Job.workspace_id == workspace_id,  # 限定所属空间
        Job.document_version_id == version_id,  # 指定文档版本
        Job.type == "parse_document",  # 仅查询解析任务
    )
    return session.scalar(statement)  # 不存在时返回 None


def reserve_parse_job_dispatch(
    session: Session, *, workspace_id: UUID, job_id: UUID, cutoff: datetime, job_type: str = "parse_document"
) -> bool:
    """原子取得本轮补投机会，发送失败也在下一等待窗口重试。"""
    statement = update(Job).where(
        Job.id == job_id,
        Job.workspace_id == workspace_id,
        Job.type == job_type,
        Job.status == "queued",
        Job.updated_at <= cutoff,
    )
    statement = statement.values(updated_at=func.now()).returning(Job.id)
    return session.scalar(statement) is not None


def list_index_jobs(session: Session, *, cutoff: datetime, status: str, limit: int = 100) -> list[Job]:
    """查询待补投或已超时的索引任务，排除删除文档与已停用空间。"""
    if cutoff.utcoffset() is None or status not in ("queued", "running") or not 1 <= limit <= 500:
        raise ValueError("索引扫描参数无效")
    statement = select(Job).join(DocumentVersion, DocumentVersion.id == Job.document_version_id)
    statement = statement.join(Document, Document.id == DocumentVersion.document_id)
    statement = statement.join(Workspace, Workspace.id == Job.workspace_id)
    last_seen = Job.updated_at if status == "queued" else func.coalesce(Job.heartbeat_at, Job.updated_at)
    version_state = (
        DocumentVersion.status == "parsing"
        if status == "queued"
        else DocumentVersion.status.in_(["chunking", "embedding"])
    )
    statement = statement.where(
        Job.type == "index_document",
        Job.status == status,
        last_seen <= cutoff,
        Document.workspace_id == Job.workspace_id,
        Document.deleted_at.is_(None),
        Workspace.status == "active",
        DocumentVersion.parsed_object_key.is_not(None),
        version_state,
    )
    return list(session.scalars(statement.order_by(last_seen.asc(), Job.id.asc()).limit(limit)))


def create_index_job(session: Session, *, workspace_id: UUID, document_version_id: UUID) -> Job:
    """创建索引任务，事务由调用方提交。"""
    job = Job(workspace_id=workspace_id, document_version_id=document_version_id, type="index_document")
    session.add(job)
    session.flush()
    return job


def _claim_job(session: Session, *, workspace_id: UUID, job_id: UUID, job_type: str) -> Job | None:
    """领取指定类型的排队任务，事务由调用方提交。"""
    statement = update(Job).where(
        Job.id == job_id, Job.workspace_id == workspace_id, Job.type == job_type, Job.status == "queued"
    )
    statement = statement.values(
        status="running", attempt=Job.attempt + 1, progress=0, error_code=None, heartbeat_at=func.now()
    )
    job = session.scalar(statement.returning(Job))
    logger.debug("job claim job_id=%s type=%s matched=%s transaction=pending", job_id, job_type, job is not None)
    return job


def claim_parse_job(session: Session, *, workspace_id: UUID, job_id: UUID) -> Job | None:
    """领取解析任务。"""
    return _claim_job(session, workspace_id=workspace_id, job_id=job_id, job_type="parse_document")


def claim_index_job(session: Session, *, workspace_id: UUID, job_id: UUID) -> Job | None:
    """领取索引任务。"""
    return _claim_job(session, workspace_id=workspace_id, job_id=job_id, job_type="index_document")


def lock_running_index_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> Job | None:
    """锁定当前执行轮次，避免任务状态在保存期间改变。"""
    statement = select(Job).where(
        Job.id == job_id,
        Job.workspace_id == workspace_id,
        Job.type == "index_document",
        Job.status == "running",
        Job.attempt == attempt,
    )
    return session.scalar(statement.with_for_update().execution_options(populate_existing=True))


def requeue_failed_index_job(session: Session, *, workspace_id: UUID, job_id: UUID, attempt: int) -> Job | None:
    """将指定失败轮次重新排队，不提交事务。"""
    statement = update(Job).where(
        Job.id == job_id,
        Job.workspace_id == workspace_id,
        Job.type == "index_document",
        Job.status == "failed",
        Job.attempt == attempt,
    )
    statement = statement.values(status="queued", progress=0, error_code=None, heartbeat_at=None)
    statement = statement.returning(Job).execution_options(populate_existing=True)
    return session.scalar(statement)


def get_queued_index_job_id(session: Session, *, workspace_id: UUID, parse_job_id: UUID) -> UUID | None:
    """查询已成功解析任务对应的待投递索引任务。"""
    version_ids = select(Job.document_version_id).where(
        Job.id == parse_job_id,
        Job.workspace_id == workspace_id,
        Job.type == "parse_document",
        Job.status == "succeeded",
    )
    statement = select(Job.id).where(
        Job.workspace_id == workspace_id,
        Job.document_version_id.in_(version_ids),
        Job.type == "index_document",
        Job.status == "queued",
    )
    return session.scalar(statement)


def get_index_job_by_version(session: Session, *, workspace_id: UUID, version_id: UUID) -> Job | None:
    """查询指定版本的索引任务。"""
    statement = select(Job).where(
        Job.workspace_id == workspace_id, Job.document_version_id == version_id, Job.type == "index_document"
    )
    return session.scalar(statement)
