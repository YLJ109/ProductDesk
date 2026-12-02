"""恢复与告警的危险边界离线检查。"""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from scripts import rebuild_vectors, report_operations


@pytest.mark.parametrize("database,expected", [("default", "default"), ("restored", "wrong")])
def test_rebuild_requires_matching_isolated_database(database, expected):
    """错误目标在连接向量库前拒绝。"""
    with patch.object(rebuild_vectors, "get_settings", return_value=SimpleNamespace(milvus_database=database)):
        with patch.object(rebuild_vectors, "create_index_store") as factory:
            with pytest.raises(ValueError):
                rebuild_vectors.rebuild(expected_database=expected, apply=True)
            factory.assert_not_called()


def test_rebuild_existing_collection_refused_and_closed():
    """已有集合不可被恢复工具覆盖。"""
    store = MagicMock()
    with patch.object(rebuild_vectors, "get_settings", return_value=SimpleNamespace(milvus_database="recovery")):
        with patch.object(rebuild_vectors, "create_index_store", return_value=store):
            with pytest.raises(ValueError, match="已存在"):
                rebuild_vectors.rebuild(expected_database="recovery", apply=True)
    store.client.close.assert_called_once()
    store.client.drop_collection.assert_not_called()


@pytest.mark.parametrize("total,failed,alert", [(9, 9, False), (10, 1, False), (10, 2, True)])
def test_model_alert_threshold(total, failed, alert):
    """至少十次调用才判断失败率，等于20%也告警。"""
    session = MagicMock()
    session.scalar.side_effect = [0, 0, 0]
    session.execute.return_value.one.return_value = (total, failed)
    report = report_operations.collect(session, now=datetime.now(UTC))
    assert ("model_failure_rate" in report["alerts"]) is alert


def test_queue_and_expired_run_alerts():
    """积压不被零模型调用掩盖。"""
    session = MagicMock()
    session.scalar.side_effect = [1, 2, 3]
    session.execute.return_value.one.return_value = (0, 0)
    assert report_operations.collect(session, now=datetime.now(UTC))["alerts"] == [
        "queue_overdue",
        "heartbeat_overdue",
        "run_overdue",
    ]
