import argparse
import sys

from app.core.config import get_settings
from app.db import model_registry  # noqa: F401  # 启动时注册全部模型
from app.jobs.celery_app import celery_app  # 后台任务应用


def main() -> None:
    """启动本地开发用的单进程 Worker。"""
    parser = argparse.ArgumentParser(description="启动解析 Worker 或独立维护 Worker")
    parser.add_argument("--maintenance", action="store_true", help="只消费维护任务队列")
    args = parser.parse_args()
    settings = get_settings()
    queue = f"{settings.celery_queue_name}.maintenance" if args.maintenance else settings.celery_queue_name
    name = "maintenance" if args.maintenance else "parser"
    celery_app.worker_main(
        [
            "worker",
            f"--loglevel={settings.log_level}",
            "--pool=solo" if sys.platform == "win32" else "--pool=prefork",
            "--concurrency=1",
            f"--queues={queue}",
            f"--hostname={name}@%h",
        ]
    )


if __name__ == "__main__":
    main()  # 通过模块启动时执行，被导入时不启动
