"""运维只读快照；告警以非零退出码交给调度器，不外发消息。"""

import argparse
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text

from app.db.session import SessionLocal
from app.modules.agent.models import AgentRun
from app.modules.conversations.models.model_call import ModelCallRecord
from app.modules.knowledge.models.job import Job


def collect(session, *, now, queue_seconds=300):
    """固定窗口、数据库只读和语句截止时间，避免失败被记录成零。"""
    with session.begin():
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        session.execute(text("SET LOCAL statement_timeout = '5000ms'"))
        waiting = session.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.status == "queued", Job.updated_at < now - timedelta(seconds=queue_seconds))
        )
        stale = session.scalar(
            select(func.count())
            .select_from(Job)
            .where(
                Job.status == "running", func.coalesce(Job.heartbeat_at, Job.updated_at) < now - timedelta(minutes=30)
            )
        )
        expired = session.scalar(
            select(func.count())
            .select_from(AgentRun)
            .where(AgentRun.status.in_(["pending", "running", "waiting"]), AgentRun.expires_at < now)
        )
        total, failed = session.execute(
            select(func.count(), func.count().filter(ModelCallRecord.status == "failed"))
            .select_from(ModelCallRecord)
            .where(ModelCallRecord.created_at >= now - timedelta(hours=1))
        ).one()
    alerts = []
    for code, count in (("queue_overdue", waiting), ("heartbeat_overdue", stale), ("run_overdue", expired)):
        if count:
            alerts.append(code)
    if total >= 10 and failed / total >= 0.2:
        alerts.append("model_failure_rate")
    return {
        "as_of": now.isoformat(),
        "queued_overdue": waiting,
        "heartbeat_overdue": stale,
        "runs_overdue": expired,
        "model_calls_last_hour": total,
        "model_failed_last_hour": failed,
        "alerts": alerts,
    }


def main():
    """告警返回1；数据库错误自然失败，不打印凭据或正文。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue-seconds", type=int, default=300)
    args = parser.parse_args()
    if args.queue_seconds < 1:
        parser.error("queue-seconds 必须大于零")
    with SessionLocal() as session:
        report = collect(session, now=datetime.now(UTC), queue_seconds=args.queue_seconds)
    print(json.dumps(report, ensure_ascii=False))
    raise SystemExit(1 if report["alerts"] else 0)


if __name__ == "__main__":
    main()
