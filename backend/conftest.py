"""pytest 配置：默认不读取本机密钥，真实依赖测试必须显式启用。"""

import os

import pytest


def pytest_addoption(parser):
    """真实依赖测试由维护者明确选择，不随默认单测运行。"""
    parser.addoption("--integration", action="store_true", help="允许隔离数据库与 Redis 测试")


def pytest_configure(config):
    """在收集应用模块前设置离线占位配置。"""
    if config.getoption("--integration"):
        return
    from app.core.config import Settings, get_settings

    Settings.model_config["env_file"] = None
    values = {
        "FRONTEND_BASE_URL": "http://localhost:5173",
        "TRUSTED_ORIGINS": '["http://localhost:5173"]',
        "DB_PASSWORD": "offline-test-only",
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "1",
        "REDIS_HOST": "127.0.0.1",
        "REDIS_PORT": "1",
        "AUTH_CODE_SECRET": "offline-test-only-secret-32-characters",
        "SMTP_USER": "tests@example.invalid",
        "SMTP_PASSWORD": "offline-test-only",
        "CELERY_BROKER_URL": "redis://127.0.0.1:1/1",
        "LLM_API_KEY": "",
        "EMBEDDING_API_KEY": "",
        "MINERU_API_TOKEN": "",
        "MODEL_CONFIG_ENCRYPTION_KEY": "",
    }
    os.environ.update(values)
    get_settings.cache_clear()


def pytest_collection_modifyitems(config, items):
    """未授权访问真实依赖时，集成检查明确显示跳过。"""
    if not config.getoption("--integration"):
        for item in items:
            if "integration" in item.keywords:
                item.add_marker(pytest.mark.skip(reason="需 --integration，默认不连接真实依赖"))
