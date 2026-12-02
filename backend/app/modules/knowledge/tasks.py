from uuid import UUID

from celery.utils.log import get_task_logger

from app.core.config import get_settings
from app.db.session import SessionLocal  # 创建独立数据库会话
from app.jobs.celery_app import celery_app
from app.jobs.maintenance import expire_document_jobs, redispatch_document_jobs
from app.modules.knowledge.dispatch import enqueue_index_job
from app.modules.knowledge.repositories import job as job_repository
from app.modules.knowledge.services.processing import (
    refresh_parse_job_heartbeat,
    run_index_job,
    run_parse_job,  # 执行解析流程
)
from app.modules.rag.vector_store import create_index_store

logger = get_task_logger(__name__)


@celery_app.task(name="knowledge.expire_parse_jobs")
def expire_parse_jobs_task() -> None:
    """执行一批超时收尾；失败交给下一轮重新检查，不自动重试解析。"""
    settings = get_settings()
    if not settings.parse_expiry_enabled:
        return  # 关闭开关后，队列中的旧扫描消息也不再执行
    total, expired, skipped, errors = expire_document_jobs(
        timeout_seconds=settings.parse_heartbeat_timeout_seconds, limit=settings.parse_expiry_batch_size
    )
    logger.info("parse expiry total=%s expired=%s skipped=%s errors=%s", total, expired, skipped, errors)
    index_total, index_expired, index_skipped, index_errors = expire_document_jobs(
        timeout_seconds=settings.index_job_timeout_seconds,
        limit=settings.parse_expiry_batch_size,
        job_type="index_document",
    )
    logger.info(
        "index expiry total=%s expired=%s skipped=%s errors=%s", index_total, index_expired, index_skipped, index_errors
    )
    if errors or index_errors:
        raise RuntimeError("部分解析任务超时收尾失败")


@celery_app.task(name="knowledge.redispatch_parse_jobs")
def redispatch_parse_jobs_task() -> None:
    """补投较早的排队任务，重复消息由数据库原子领取拦截。"""
    settings = get_settings()
    if not settings.parse_redispatch_enabled:
        return
    total, sent, failed = redispatch_document_jobs(
        min_age_seconds=settings.parse_redispatch_min_age_seconds, limit=settings.parse_redispatch_batch_size
    )
    logger.info("parse redispatch total=%s sent=%s failed=%s", total, sent, failed)
    index_total, index_sent, index_failed = redispatch_document_jobs(
        min_age_seconds=settings.parse_redispatch_min_age_seconds,
        limit=settings.parse_redispatch_batch_size,
        job_type="index_document",
    )
    logger.info("index redispatch total=%s sent=%s failed=%s", index_total, index_sent, index_failed)
    if failed or index_failed:
        raise RuntimeError("部分解析任务补投失败")


@celery_app.task(name="knowledge.ping")
def ping() -> None:
    logger.info("knowledge.ping: pong")


def send_parse_job_heartbeat(workspace_id: UUID, job_id: UUID, attempt: int) -> bool:
    """使用独立数据库会话，发送一次当前轮次的心跳。"""
    with SessionLocal() as session:  # 每次新建会话，结束后自动关闭
        return refresh_parse_job_heartbeat(
            session,
            workspace_id=workspace_id,
            job_id=job_id,
            attempt=attempt,  # 必须使用领取任务时取得的轮次
        )


@celery_app.task(name="knowledge.parse_document")
def parse_document_task(workspace_id: str, job_id: str) -> None:
    """解析完成后，投递数据库中已创建的索引任务。"""
    workspace_uuid, job_uuid = UUID(workspace_id), UUID(job_id)

    def heartbeat(attempt: int) -> bool:
        return send_parse_job_heartbeat(workspace_uuid, job_uuid, attempt)

    with SessionLocal() as session:
        completed = run_parse_job(session, workspace_id=workspace_uuid, job_id=job_uuid, heartbeat=heartbeat)
        with session.begin():
            index_job_id = job_repository.get_queued_index_job_id(
                session, workspace_id=workspace_uuid, parse_job_id=job_uuid
            )

    if index_job_id is not None:
        enqueue_index_job(workspace_id=workspace_uuid, job_id=index_job_id)

    logger.info("parse task workspace_id=%s job_id=%s completed=%s", workspace_id, job_id, completed)


@celery_app.task(name="knowledge.index_document")
def index_document_task(workspace_id: str, job_id: str) -> None:
    """创建客户端并执行索引，结束后关闭 Milvus 连接。"""
    workspace_uuid, job_uuid = UUID(workspace_id), UUID(job_id)
    store = create_index_store()
    try:
        with SessionLocal() as session:
            completed = run_index_job(session, store, workspace_id=workspace_uuid, job_id=job_uuid)
    finally:
        store.client.close()

    logger.info("index task workspace_id=%s job_id=%s completed=%s", workspace_id, job_id, completed)
