from app.db import model_registry  # noqa: F401，启动时注册全部模型
from app.core.config import get_settings
from app.jobs.celery_app import celery_app  # 后台任务应用


def main() -> None:
    """启动本地开发用的单进程 Worker。"""
    celery_app.worker_main(["worker", f"--loglevel={get_settings().log_level}", "--pool=solo", "--concurrency=1"])


if __name__ == "__main__":
    main()  # 通过模块启动时执行，被导入时不启动