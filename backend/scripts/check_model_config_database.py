"""平台模型配置真实隔离 PostgreSQL/Redis 验收。"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.common.web.exception_handlers import register_exception_handlers
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db import model_registry  # noqa: F401
from app.db.base import Base
from app.db.session import engine, get_db
from app.modules.auth.models.user import User
from app.modules.auth.repositories import sessions
from app.modules.platform import model_config
from app.modules.platform.models import ModelConfiguration, PlatformAuditLog
from app.modules.platform.router import router
from app.modules.platform.schemas import ModelConfigurationWrite


def main():
    """只修改随机测试 schema，不授予任何真实账号权限。"""
    settings = get_settings()
    if os.getenv("PLATFORM_TEST_ISOLATED") != "1" or settings.db_host != "postgres":
        raise SystemExit("仅允许在 productdesk-p8 隔离容器运行")
    schema = "p8_models_" + uuid4().hex
    tokens = []
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_engine = engine.execution_options(schema_translate_map={None: schema})
    try:
        Base.metadata.create_all(test_engine)
        admin_id, user_id = uuid4(), uuid4()
        with Session(test_engine) as session, session.begin():
            session.add_all(
                [
                    User(id=admin_id, email="model-admin@example.com", password_hash="test", is_platform_admin=True),
                    User(id=user_id, email="model-user@example.com", password_hash="test"),
                ]
            )
        for user_id_value in (admin_id, user_id):
            tokens.append(sessions.create_session(redis_client, user_id_value, 1, ttl_seconds=180))
        csrf = sessions.get_session(redis_client, tokens[0]).csrf_token

        def database():
            with Session(test_engine, expire_on_commit=False) as session:
                yield session

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        register_exception_handlers(app)
        app.dependency_overrides[get_db] = database
        body = {
            "expected_version": 0,
            "active_provider": "bailian",
            "cloud": {"base_url": "http://127.0.0.1:8000/v1", "model": "cloud-test", "api_key": "fixture-secret"},
            "local": {"base_url": "http://127.0.0.1:11434/v1", "model": "local-test"},
            "reason": "隔离配置验收",
        }
        path = "/api/v1/platform/model-config"
        with TestClient(app) as client:
            assert client.get(path).status_code == 401
            client.cookies.set(settings.session_cookie_name, tokens[1])
            assert client.get(path).status_code == 403
            client.cookies.set(settings.session_cookie_name, tokens[0])
            assert client.put(path, json=body).status_code == 403
            headers = {"X-CSRF-Token": csrf}
            assert (
                client.put(path, json=body, headers={**headers, "Origin": "https://untrusted.invalid"}).status_code
                == 403
            )
            saved = client.put(path, json=body, headers=headers)
            assert saved.status_code == 200, saved.text
            assert saved.json()["version"] == 1
            assert "fixture-secret" not in saved.text and "api_key" not in saved.json()["cloud"]
            assert saved.headers["cache-control"] == "no-store"
            assert client.put(path, json=body, headers=headers).status_code == 409
            probe = {
                "provider": "bailian",
                "connection": {key: value for key, value in body["cloud"].items() if key != "api_key"},
            }
            with patch.object(
                model_config,
                "test_connection",
                new=AsyncMock(return_value={"ok": True, "duration_ms": 1, "message": "fixture"}),
            ) as mock_probe:
                assert client.post(path + "/test", json=probe, headers=headers).status_code == 200
                assert client.post(path + "/test", json=probe, headers=headers).status_code == 429
                mock_probe.assert_awaited_once()
            redis_client.delete(f"model-config:test:{admin_id}")
            with patch.object(redis_client, "set", side_effect=RuntimeError("injected cache failure")):
                assert client.post(path + "/test", json=probe, headers=headers).status_code == 503

        with Session(test_engine) as session:
            row = session.get(ModelConfiguration, 1)
            assert row.cloud_secret and "fixture-secret" not in row.cloud_secret
            audit = session.scalar(select(PlatformAuditLog))
            assert "fixture-secret" not in json.dumps(audit.changes) and "api_key" not in json.dumps(audit.changes)
            session.rollback()
            runtime = model_config.load_runtime_model(session)
            assert runtime.connection.model == "cloud-test" and runtime.api_key.get_secret_value() == "fixture-secret"
        payload = ModelConfigurationWrite.model_validate(
            {**body, "expected_version": 1, "active_provider": "ollama", "cloud": {**body["cloud"], "api_key": None}}
        )
        token = model_config.current_model.set(runtime)
        try:
            with Session(test_engine) as session:
                result = model_config.save_configuration(session, admin_id, payload)
                assert result.active_provider == "ollama" and result.version == 2
            assert model_config.load_runtime_model().connection.model == "cloud-test"
        finally:
            model_config.current_model.reset(token)
        with Session(test_engine) as session:
            assert model_config.load_runtime_model(session).connection.model == "local-test"
        print("PASS: 真实权限/CSRF/来源、版本冲突、加密且不回显、切换与旧轮次快照不变")
        barrier = Barrier(2)

        def save_once(index):
            update = payload.model_copy(update={"expected_version": 2, "reason": f"并发{index}"})
            with Session(test_engine) as session:
                barrier.wait(timeout=10)
                try:
                    model_config.save_configuration(session, admin_id, update)
                    return "saved"
                except RuntimeError:
                    return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(save_once, range(2))) == ["conflict", "saved"]

        def fail_audit(*args):
            raise RuntimeError("injected audit failure")

        event.listen(PlatformAuditLog, "before_insert", fail_audit)
        try:
            with Session(test_engine) as session:
                try:
                    model_config.save_configuration(
                        session, admin_id, payload.model_copy(update={"expected_version": 3})
                    )
                except RuntimeError as exc:
                    assert str(exc) == "injected audit failure"
                else:
                    raise AssertionError("故障未触发")
        finally:
            event.remove(PlatformAuditLog, "before_insert", fail_audit)
        with Session(test_engine) as session:
            assert session.get(ModelConfiguration, 1).version == 3
            assert session.scalar(select(func.count(PlatformAuditLog.id))) == 3
        clear = payload.model_copy(update={"expected_version": 3})
        clear.cloud.clear_api_key = True
        with Session(test_engine) as session:
            cleared = model_config.save_configuration(session, admin_id, clear)
            assert not cleared.cloud.has_api_key
        print("PASS: 并发一次成功、审计失败配置回滚、显式清空密钥不回落到 env")
    finally:
        for token in tokens:
            sessions.delete_session(redis_client, token)
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次模型配置测试 schema 与会话")


if __name__ == "__main__":
    main()
