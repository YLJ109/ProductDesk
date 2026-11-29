"""手动入口与定时任务共用的超时扫描编排，不重新入队。"""

import logging
from datetime import UTC, datetime, timedelta

from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.knowledge.repositories.job import list_stale_parse_jobs
from app.modules.knowledge.services.processing import expire_parse_job

logger = logging.getLogger(__name__)


def expire_parse_jobs(
    *, timeout_seconds: int = 1800, limit: int = 100, dry_run: bool = False
) -> tuple[int, int, int, int]:
    """返回候选、收尾成功、跳过、异常数量；每条任务使用独立事务。"""
    if not 600 <= timeout_seconds <= 604800 or not 1 <= limit <= 500:
        raise ValueError("超时秒数须为 600～604800，每批数量须为 1～500")
    cutoff = datetime.now(UTC) - timedelta(seconds=timeout_seconds)
    with SessionLocal() as session, session.begin():
        candidates = [
            (job.workspace_id, job.id, job.attempt)
            for job in list_stale_parse_jobs(session, cutoff=cutoff, limit=limit)
        ]

    expired = skipped = errors = 0
    for workspace_id, job_id, attempt in candidates:
        if dry_run:
            logger.info("parse timeout candidate workspace_id=%s job_id=%s attempt=%s", workspace_id, job_id, attempt)
            continue
        try:
            with SessionLocal() as session:
                updated = expire_parse_job(
                    session, workspace_id=workspace_id, job_id=job_id, attempt=attempt, cutoff=cutoff
                )
            if updated:
                expired += 1
            else:
                skipped += 1
        except Exception:
            errors += 1
            logger.exception("parse timeout cleanup failed workspace_id=%s job_id=%s", workspace_id, job_id)
    return len(candidates), expired, skipped, errors
