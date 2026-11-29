"""定时任务调度入口，Beat 只负责投递，维护 Worker 执行扫描。"""

from pathlib import Path

from app.common.utils.paths import resolve_project_path
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.jobs.celery_app import celery_app


def main() -> None:
    settings = get_settings()
    configure_logging("beat")
    directory = resolve_project_path(Path("backend/runtime"))
    directory.mkdir(parents=True, exist_ok=True)
    celery_app.Beat(
        loglevel=settings.log_level,
        schedule=str(directory / "celerybeat-schedule"),
        pidfile=str(directory / "celerybeat.pid"),
    ).run()


if __name__ == "__main__":
    main()
