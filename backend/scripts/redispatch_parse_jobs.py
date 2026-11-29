"""手动补投旧排队任务；不恢复执行中或失败任务。"""

import argparse
import logging
from datetime import UTC, datetime, timedelta

from app.core.logging import configure_logging
from app.db import model_registry  # noqa: F401  # 注册模型及外键目标
from app.db.session import SessionLocal
from app.modules.knowledge.dispatch import enqueue_parse_job
from app.modules.knowledge.repositories.job import list_queued_parse_jobs

logger = logging.getLogger(__name__)


def redispatch_parse_jobs(
    *, min_age_seconds: int = 300, limit: int = 100, dry_run: bool = False
) -> tuple[int, int, int]:
    """返回候选、发送成功、发送失败数量；dry_run 仅查看，不发送消息。"""
    if not 1 <= min_age_seconds <= 604800:
        raise ValueError("等待时间必须为 1～604800 秒")
    if not 1 <= limit <= 500:
        raise ValueError("每批任务数量必须为 1～500")

    cutoff = datetime.now(UTC) - timedelta(seconds=min_age_seconds)
    with SessionLocal() as session, session.begin():
        jobs = list_queued_parse_jobs(session, cutoff=cutoff, limit=limit)
        candidates = [(job.workspace_id, job.id) for job in jobs]  # 取出普通编号，避免事务外访问模型

    sent = failed = 0
    for workspace_id, job_id in candidates:
        if dry_run:
            logger.info("parse redispatch candidate workspace_id=%s job_id=%s", workspace_id, job_id)
            continue
        try:
            enqueue_parse_job(workspace_id=workspace_id, job_id=job_id)  # 查询会话已关闭
        except Exception:
            failed += 1
            logger.exception("parse redispatch failed workspace_id=%s job_id=%s", workspace_id, job_id)
        else:
            sent += 1  # 仅表示消息已发送，不代表解析完成
    return len(candidates), sent, failed


def main() -> None:
    parser = argparse.ArgumentParser(description="补投等待较久的文档解析任务")
    parser.add_argument("--min-age-seconds", type=int, default=300, help="最少等待秒数，默认 300")
    parser.add_argument("--limit", type=int, default=100, help="本次最多处理条数，默认 100")
    parser.add_argument("--dry-run", action="store_true", help="仅查看候选任务，不发送消息")
    args = parser.parse_args()
    if not 1 <= args.min_age_seconds <= 604800 or not 1 <= args.limit <= 500:
        parser.error("等待时间须为 1～604800 秒，每批数量须为 1～500")
    configure_logging("redispatch")
    total, sent, failed = redispatch_parse_jobs(
        min_age_seconds=args.min_age_seconds, limit=args.limit, dry_run=args.dry_run
    )
    print(f"候选任务：{total}，发送成功：{sent}，发送失败：{failed}")
    if failed:
        raise SystemExit(1)  # 方便后续调度工具识别发送失败


if __name__ == "__main__":
    main()
