from celery import Celery

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery("productdesk", broker=settings.celery_broker_url.get_secret_value())

celery_app.conf.update(
    imports=("app.modules.knowledge.tasks",),  # 加载业务任务
    task_default_queue = settings.celery_queue_name,
    task_serializer = "json",
    accept_content = ["json"],
    task_ignore_result = True,
    worker_prefetch_multiplier = 1,
    broker_connection_retry_on_startup = True,
    timezone="UTC",
    enable_utc=True,
)



from celery.signals import setup_logging
from app.core.logging import configure_logging


@setup_logging.connect
def configure_worker_logging(**kwargs) -> None:
    configure_logging("worker")  # 避免 Celery 覆盖统一日志格式


from celery.signals import task_failure
import logging


@task_failure.connect
def log_task_failure(sender=None, task_id=None, **kwargs) -> None:
    logging.getLogger(__name__).error("task failed task_name=%s task_id=%s", getattr(sender, "name", "unknown"), task_id)  # 不输出任务参数
