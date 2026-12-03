"""持续只读探测并输出状态变化；由现有监控采集stdout，不自动外发通知。"""

import argparse
import json
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path

from pymilvus import MilvusClient
from sqlalchemy.orm import Session

from app.api.health import _database_ready, _redis_ready
from app.core.config import get_settings
from app.db.session import engine
from scripts.report_operations import collect


def snapshot(path: Path, minimum_free_bytes: int) -> dict:
    """故障按依赖记录，不输出连接地址、凭据或业务正文。"""
    checks = {"database": _database_ready(), "redis": _redis_ready()}
    alerts = [name + "_unavailable" for name, ready in checks.items() if not ready]
    client = None
    try:
        settings = get_settings()
        client = MilvusClient(
            uri=str(settings.milvus_uri),
            token=settings.milvus_token.get_secret_value(),
            db_name=settings.milvus_database,
            timeout=3,
        )
        client.list_collections(timeout=3)
    except Exception:
        alerts.append("milvus_unavailable")
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                alerts.append("milvus_close_failed")
    try:
        if shutil.disk_usage(path).free < minimum_free_bytes:
            alerts.append("disk_space_low")
    except OSError:
        alerts.append("disk_probe_failed")
    if checks["database"]:
        try:
            with Session(engine) as session:
                alerts.extend(collect(session, now=datetime.now(UTC))["alerts"])
        except Exception:
            alerts.append("operations_query_failed")
    return {"checked_at": datetime.now(UTC).isoformat(), "alerts": sorted(set(alerts))}


def transition(previous: list[str] | None, current: dict) -> dict | None:
    """同一故障保持安静；首次、变化和恢复均可由采集方追踪。"""
    if previous == current["alerts"]:
        return None
    return {**current, "event": "alert" if current["alerts"] else "healthy" if previous is None else "recovered"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--disk-path", type=Path, default=Path.cwd())
    parser.add_argument("--minimum-free-gib", type=int, default=2)
    args = parser.parse_args()
    if args.interval < 10 or args.minimum_free_gib < 1:
        parser.error("间隔至少10秒，磁盘阈值至少1GiB")
    previous = None
    while True:
        current = snapshot(args.disk_path, args.minimum_free_gib * 1024**3)
        event = transition(previous, current)
        if event:
            print(json.dumps(event, ensure_ascii=False), flush=True)
        previous = current["alerts"]
        if args.once:
            raise SystemExit(int(bool(previous)))
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
