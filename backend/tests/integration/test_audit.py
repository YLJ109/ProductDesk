"""复用已有随机 schema 验证，失败时保留原始断言。"""

import importlib

import pytest


@pytest.mark.integration
@pytest.mark.parametrize(
    "module", ["check_workspace_audit_database", "check_workspace_lifecycle_audit", "check_workspace_audit_query"]
)
def test_audit_transactions(module):
    """每个检查自己创建并清理唯一 schema，不修改业务记录。"""
    importlib.import_module(f"scripts.{module}").main()


@pytest.mark.integration
def test_dependency_readiness():
    """使用真实短连接验证 PostgreSQL/Redis 就绪。"""
    from app.api.health import _database_ready, _redis_ready

    assert _database_ready()
    assert _redis_ready()
