"""部署限流配置实际加载，避免字段存在但被环境白名单过滤。"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.parametrize(
    "name,value",
    [
        ("chat_user_concurrency", 3),
        ("chat_workspace_concurrency", 12),
        ("chat_user_requests_per_minute", 45),
        ("chat_workspace_requests_per_minute", 200),
        ("chat_workspace_daily_turns", 2000),
    ],
)
def test_generation_limit_environment_is_loaded(monkeypatch, name, value):
    monkeypatch.setenv(name.upper(), str(value))
    assert getattr(Settings(_env_file=None), name) == value


@pytest.mark.parametrize("name", ["chat_user_concurrency", "chat_workspace_daily_turns"])
def test_invalid_generation_limit_is_rejected(monkeypatch, name):
    monkeypatch.setenv(name.upper(), "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
