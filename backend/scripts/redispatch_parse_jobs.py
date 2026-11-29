"""手动补投旧排队任务，不恢复执行中或失败任务。"""

import argparse

from app.core.logging import configure_logging
from app.jobs.maintenance import redispatch_parse_jobs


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
