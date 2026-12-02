import logging

from celery import Celery
from celery.signals import setup_logging, task_failure

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()

celery_app = Celery("productdesk", broker=settings.celery_broker_url.get_secret_value())

celery_app.conf.update(
    imports=("app.modules.knowledge.tasks", "app.modules.agent.tasks"),  # 加载业务任务
    task_default_queue=settings.celery_queue_name,
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    worker_prefetch_multiplier=1,
    task_annotations={"knowledge.parse_document": {"time_limit": settings.parse_task_time_limit_seconds}},
    worker_max_memory_per_child=settings.parse_worker_max_memory_kb,
    worker_max_tasks_per_child=20,
    broker_connection_retry_on_startup=True,
    timezone="UTC",
    enable_utc=True,
    task_routes={
        "knowledge.expire_parse_jobs": {"queue": f"{settings.celery_queue_name}.maintenance"},
        "knowledge.redispatch_parse_jobs": {"queue": f"{settings.celery_queue_name}.maintenance"},
        "agent.expire_runs": {"queue": f"{settings.celery_queue_name}.maintenance"},
    },  # 维护任务与解析任务隔离，避免被阻塞的解析占住扫描执行者
    beat_schedule={
        "expire-stale-parse-jobs": {
            "task": "knowledge.expire_parse_jobs",
            "schedule": settings.parse_expiry_interval_seconds,
            "options": {"expires": settings.parse_expiry_interval_seconds},
        }
    }
    if settings.parse_expiry_enabled
    else {},
)


if settings.parse_redispatch_enabled:
    celery_app.conf.beat_schedule["redispatch-queued-parse-jobs"] = {
        "task": "knowledge.redispatch_parse_jobs",
        "schedule": settings.parse_redispatch_interval_seconds,
        "options": {"expires": settings.parse_redispatch_interval_seconds},
    }


if settings.agent_expiry_enabled:
    celery_app.conf.beat_schedule["expire-agent-runs"] = {
        "task": "agent.expire_runs",
        "schedule": settings.agent_expiry_interval_seconds,
        "options": {"expires": settings.agent_expiry_interval_seconds},
    }


@setup_logging.connect
def configure_worker_logging(**kwargs) -> None:
    configure_logging("worker")  # 避免 Celery 覆盖统一日志格式


@task_failure.connect
def log_task_failure(sender=None, task_id=None, **kwargs) -> None:
    logging.getLogger(__name__).error(
        "task failed task_name=%s task_id=%s", getattr(sender, "name", "unknown"), task_id
    )  # 不输出任务参数
