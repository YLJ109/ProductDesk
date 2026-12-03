"""告警状态变化与恢复记录。"""

from scripts.monitor_operations import transition


def test_alert_change_and_recovery():
    assert transition(None, {"alerts": []})["event"] == "healthy"
    assert transition([], {"alerts": []}) is None
    assert transition([], {"alerts": ["redis_unavailable"]})["event"] == "alert"
    assert transition(["redis_unavailable"], {"alerts": ["redis_unavailable"]}) is None
    assert transition(["redis_unavailable"], {"alerts": []})["event"] == "recovered"
