"""手动入口与定时任务共用的超时扫描编排，支持超时扫描和旧排队任务补投。"""

import logging
from datetime import UTC, datetime, timedelta

from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.knowledge.repositories.job import (
    list_index_jobs,
    list_queued_parse_jobs,
    list_stale_parse_jobs,
    reserve_parse_job_dispatch,
)
from app.modules.knowledge.services.processing import expire_index_job, expire_parse_job

logger = logging.getLogger(__name__)


def expire_document_jobs(
    *, timeout_seconds: int = 1800, limit: int = 100, dry_run: bool = False, job_type: str = "parse_document"
) -> tuple[int, int, int, int]:
    """返回候选、收尾成功、跳过、异常数量；每条任务使用独立事务。"""
    if not 600 <= timeout_seconds <= 604800 or not 1 <= limit <= 500:
        raise ValueError("超时秒数须为 600～604800，每批数量须为 1～500")
    if job_type not in ("parse_document", "index_document"):
        raise ValueError("不支持的文档任务类型")
    cutoff = datetime.now(UTC) - timedelta(seconds=timeout_seconds)
    with SessionLocal() as session, session.begin():
        candidates = [
            (job.workspace_id, job.id, job.attempt)
            for job in (
                list_stale_parse_jobs(session, cutoff=cutoff, limit=limit)
                if job_type == "parse_document"
                else list_index_jobs(session, cutoff=cutoff, limit=limit, status="running")
            )
        ]

    expired = skipped = errors = 0
    for workspace_id, job_id, attempt in candidates:
        if dry_run:
            logger.info(
                "document timeout type=%s workspace_id=%s job_id=%s attempt=%s", job_type, workspace_id, job_id, attempt
            )
            continue
        try:
            with SessionLocal() as session:
                expire = expire_parse_job if job_type == "parse_document" else expire_index_job
                updated = expire(session, workspace_id=workspace_id, job_id=job_id, attempt=attempt, cutoff=cutoff)
            if updated:
                expired += 1
            else:
                skipped += 1
        except Exception:
            errors += 1
            logger.exception(
                "document timeout cleanup failed type=%s workspace_id=%s job_id=%s", job_type, workspace_id, job_id
            )
    return len(candidates), expired, skipped, errors


def redispatch_document_jobs(
    *, min_age_seconds: int = 300, limit: int = 100, dry_run: bool = False, job_type: str = "parse_document"
) -> tuple[int, int, int]:
    """返回候选、发送成功、发送失败数量；dry_run 仅查看，不发送消息。"""
    if not 1 <= min_age_seconds <= 604800:
        raise ValueError("等待时间必须为 1～604800 秒")
    if not 1 <= limit <= 500:
        raise ValueError("每批任务数量必须为 1～500")
    if job_type not in ("parse_document", "index_document"):
        raise ValueError("不支持的文档任务类型")

    from app.modules.knowledge.dispatch import enqueue_index_job, enqueue_parse_job

    cutoff = datetime.now(UTC) - timedelta(seconds=min_age_seconds)
    with SessionLocal() as session, session.begin():
        jobs = (
            list_queued_parse_jobs(session, cutoff=cutoff, limit=limit)
            if job_type == "parse_document"
            else list_index_jobs(session, cutoff=cutoff, limit=limit, status="queued")
        )
        candidates = [(job.workspace_id, job.id) for job in jobs]  # 取出普通编号，避免事务外访问模型

    sent = failed = 0
    for workspace_id, job_id in candidates:
        if dry_run:
            logger.info("document redispatch type=%s workspace_id=%s job_id=%s", job_type, workspace_id, job_id)
            continue
        try:
            with SessionLocal() as session, session.begin():
                options = {} if job_type == "parse_document" else {"job_type": job_type}
                reserved = reserve_parse_job_dispatch(
                    session, workspace_id=workspace_id, job_id=job_id, cutoff=cutoff, **options
                )
            if not reserved:
                continue  # 已被其他维护进程补投，或 Worker 已领取
            enqueue = enqueue_parse_job if job_type == "parse_document" else enqueue_index_job
            enqueue(workspace_id=workspace_id, job_id=job_id)  # 预留事务已提交，发送时不持锁
        except Exception:
            failed += 1
            logger.exception(
                "document redispatch failed type=%s workspace_id=%s job_id=%s", job_type, workspace_id, job_id
            )
        else:
            sent += 1  # 仅表示消息已发送，不代表解析完成
    return len(candidates), sent, failed


# 已有运维命令保留入口；新业务统一使用 document 名称。
expire_parse_jobs = expire_document_jobs
redispatch_parse_jobs = redispatch_document_jobs
