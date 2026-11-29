from uuid import UUID

from celery.utils.log import get_task_logger

from app.core.config import get_settings
from app.db.session import SessionLocal  # 创建独立数据库会话
from app.jobs.celery_app import celery_app
from app.jobs.maintenance import expire_parse_jobs
from app.modules.knowledge.services.processing import (
    refresh_parse_job_heartbeat,
    run_parse_job,  # 执行解析流程
)

logger = get_task_logger(__name__)


@celery_app.task(name="knowledge.expire_parse_jobs")
def expire_parse_jobs_task() -> None:
    """执行一批超时收尾；失败交给下一轮重新检查，不自动重试解析。"""
    settings = get_settings()
    if not settings.parse_expiry_enabled:
        return  # 关闭开关后，队列中的旧扫描消息也不再执行
    total, expired, skipped, errors = expire_parse_jobs(
        timeout_seconds=settings.parse_heartbeat_timeout_seconds, limit=settings.parse_expiry_batch_size
    )
    logger.info("parse expiry total=%s expired=%s skipped=%s errors=%s", total, expired, skipped, errors)
    if errors:
        raise RuntimeError("部分解析任务超时收尾失败")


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
    """执行解析任务，并提供使用独立数据库会话的心跳函数。"""
    workspace_uuid = UUID(workspace_id)  # 队列字符串转为空间编号
    job_uuid = UUID(job_id)  # 队列字符串转为任务编号

    def heartbeat(attempt: int) -> bool:
        return send_parse_job_heartbeat(workspace_uuid, job_uuid, attempt)  # 每次调用创建独立会话

    with SessionLocal() as session:
        completed = run_parse_job(
            session,
            workspace_id=workspace_uuid,
            job_id=job_uuid,
            heartbeat=heartbeat,  # 传入函数，由解析流程按需调用
        )

    logger.info("parse task workspace_id:%s, job_id:%s, completed:%s", workspace_id, job_id, completed)
