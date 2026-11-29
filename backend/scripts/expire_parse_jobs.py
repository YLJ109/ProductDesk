"""手动收尾无心跳任务，支持 --dry-run 只查看。"""

import argparse

from app.core.logging import configure_logging
from app.jobs.maintenance import expire_parse_jobs


def main() -> None:
    parser = argparse.ArgumentParser(description="将无心跳解析任务及版本标记失败，不重新执行")
    parser.add_argument("--timeout-seconds", type=int, default=1800, help="无心跳阈值，默认 1800 秒，最小 600 秒")
    parser.add_argument("--limit", type=int, default=100, help="每次最多扫描条数，默认 100")
    parser.add_argument("--dry-run", action="store_true", help="只查看候选，不修改任务或版本")
    args = parser.parse_args()
    if not 600 <= args.timeout_seconds <= 604800 or not 1 <= args.limit <= 500:
        parser.error("超时秒数须为 600～604800，每批数量须为 1～500")
    configure_logging("expire-parse")
    total, expired, skipped, errors = expire_parse_jobs(
        timeout_seconds=args.timeout_seconds, limit=args.limit, dry_run=args.dry_run
    )
    print(f"候选：{total}，收尾成功：{expired}，跳过：{skipped}，异常：{errors}")
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
