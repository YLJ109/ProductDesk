"""只读统计元数据到期范围，不具备删除或更新功能。"""

import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.modules.conversations.models.model_call import ModelCallRecord
from app.modules.platform.models import PlatformAuditLog


def collect_report(session: Session, *, now: datetime, usage_days: int, audit_days: int) -> dict:
    """同一只读快照核对维护窗口；阈值前为候选，等于阈值仍保留。"""
    if now.utcoffset() is None:
        raise ValueError("统计时间必须包含时区")
    if any(type(days) is not int or not 1 <= days <= 3650 for days in (usage_days, audit_days)):
        raise ValueError("保留窗口必须为 1～3650 天的整数")
    tables = {}
    with session.begin():
        # 由数据库强制只读；大表扫描超时则报告失败，不静默输出零。
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        session.execute(text("SET LOCAL statement_timeout = '5000ms'"))
        for model, days in ((ModelCallRecord, usage_days), (PlatformAuditLog, audit_days)):
            cutoff = now - timedelta(days=days)
            total, candidates, oldest = session.execute(
                select(
                    func.count(model.id),
                    func.count(model.id).filter(model.created_at < cutoff),
                    func.min(model.created_at),
                )
            ).one()
            tables[model.__tablename__] = {
                "retention_days": days,
                "cutoff": cutoff.isoformat(),
                "total_records": total,
                "candidate_records": candidates,
                "oldest_record_at": oldest.isoformat() if oldest else None,
            }
    return {"mode": "report_only", "as_of": now.isoformat(), "tables": tables}


def main():
    """输出安全元信息；不打印连接地址、凭据、账号或正文。"""
    settings = get_settings()
    with SessionLocal() as session:
        report = collect_report(
            session,
            now=datetime.now(UTC),
            usage_days=settings.model_usage_retention_days,
            audit_days=settings.platform_audit_retention_days,
        )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
