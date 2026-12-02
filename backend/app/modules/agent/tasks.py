import logging

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.jobs.celery_app import celery_app
from app.modules.agent.run_service import expire_runs

logger = logging.getLogger(__name__)


@celery_app.task(name="agent.expire_runs")
def expire_runs_task() -> None:
    """扫描已到期执行，失败由下一轮扫描重新处理。"""
    settings = get_settings()
    if not settings.agent_expiry_enabled:
        return

    with SessionLocal() as session:
        expired = expire_runs(session, limit=settings.agent_expiry_batch_size)

    logger.info("agent expiry expired=%s", expired)
