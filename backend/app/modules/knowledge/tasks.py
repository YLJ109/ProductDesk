from celery.utils.log import get_task_logger

from app.jobs.celery_app import celery_app

logger = get_task_logger(__name__)

@celery_app.task(name="knowledge.ping")
def ping() -> None:
    logger.info("knowledge.ping: pong")