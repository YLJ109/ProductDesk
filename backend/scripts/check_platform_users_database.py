"""P8 隔离 PostgreSQL/Redis 验收账号接口、事务及并发，不操作真实账号。"""

import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.modules.auth.models.user import User
from app.modules.auth.repositories import sessions
from app.modules.platform.models import PlatformAuditLog
from app.modules.platform.router import router
from app.modules.platform.service import change_user_status


def main() -> None:
    """随机 schema 隔离账号，真实认证依赖仅替换数据库连接。"""
    settings = get_settings()
    if os.getenv("PLATFORM_TEST_ISOLATED") != "1" or settings.db_host != "postgres":
        raise SystemExit("仅允许在 productdesk-p8 隔离容器运行。")
    subprocess.run(["alembic", "upgrade", "head"], check=True)
    schema = "p8_users_" + uuid4().hex
    tokens = []
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_engine = engine.execution_options(schema_translate_map={None: schema})
    try:
        User.__table__.create(test_engine)
        PlatformAuditLog.__table__.create(test_engine)
        admin_id, target_id = uuid4(), uuid4()
        with Session(test_engine) as session, session.begin():
            session.add_all(
                [
                    User(id=admin_id, email="admin@example.com", password_hash="test", is_platform_admin=True),
                    User(id=target_id, email="target@example.com", password_hash="test"),
                ]
            )
        for user_id in (admin_id, target_id):
            tokens.append(sessions.create_session(redis_client, user_id, 1, ttl_seconds=180))
        csrf = sessions.get_session(redis_client, tokens[0]).csrf_token

        def database():
            with Session(test_engine, expire_on_commit=False) as session:
                yield session

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = database
        with TestClient(app) as client:
            path = f"/api/v1/platform/users/{target_id}/status"
            payload = {"status": "disabled", "expected_version": 1, "reason": "隔离测试"}
            assert client.patch(path, json=payload).status_code == 401
            client.cookies.set(settings.session_cookie_name, tokens[1])
            assert client.get("/api/v1/platform/users").status_code == 403
            client.cookies.set(settings.session_cookie_name, tokens[0])
            assert client.patch(path, json=payload).status_code == 403
            headers = {"X-CSRF-Token": csrf}
            assert (
                client.patch(path, json=payload, headers={**headers, "Origin": "https://untrusted.invalid"}).status_code
                == 403
            )
            assert client.patch(path, json={**payload, "is_platform_admin": True}, headers=headers).status_code == 422
            listing = client.get("/api/v1/platform/users?page_size=1")
            assert listing.status_code == 200 and listing.json()["total"] == 2
            assert len(listing.json()["items"]) == 1 and "password_hash" not in listing.text
            response = client.patch(path, json=payload, headers=headers)
            assert response.status_code == 200, response.text
            assert response.json()["session_version"] == 2
            assert client.patch(path, json=payload, headers=headers).status_code == 409
            client.cookies.set(settings.session_cookie_name, tokens[1])
            assert client.get("/api/v1/platform/users").status_code == 401
            client.cookies.set(settings.session_cookie_name, tokens[0])
            response = client.patch(path, json={**payload, "status": "active", "expected_version": 2}, headers=headers)
            assert response.status_code == 200 and response.json()["session_version"] == 3
            client.cookies.set(settings.session_cookie_name, tokens[1])
            assert client.get("/api/v1/platform/users").status_code == 401
        print("PASS: 登录/权限/CSRF/来源/字段校验、分页、启停、旧会话失效与版本冲突")

        barrier = Barrier(2)

        def disable(_index):
            with Session(test_engine, expire_on_commit=False) as session:
                barrier.wait(timeout=10)
                try:
                    change_user_status(
                        session, admin_id, target_id, status="disabled", expected_version=3, reason="并发"
                    )
                    return "ok"
                except ValueError as exc:
                    assert "信息已变化" in str(exc)
                    return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(disable, range(2))) == ["conflict", "ok"]

        def fail_audit(*_args):
            raise RuntimeError("injected audit failure")

        event.listen(PlatformAuditLog, "before_insert", fail_audit)
        try:
            with Session(test_engine) as session:
                try:
                    change_user_status(session, admin_id, target_id, status="active", expected_version=4, reason="回滚")
                except RuntimeError as exc:
                    assert str(exc) == "injected audit failure"
                else:
                    raise AssertionError("故障未触发")
        finally:
            event.remove(PlatformAuditLog, "before_insert", fail_audit)
        with Session(test_engine) as session:
            target = session.get(User, target_id)
            assert target.status == "disabled" and target.session_version == 4
            assert session.scalar(select(func.count(PlatformAuditLog.id))) == 3
        print("PASS: 并发仅一次变更、审计失败完整回滚、仅成功变更产生三条审计")
    finally:
        for token in tokens:
            sessions.delete_session(redis_client, token)
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("已清理本次测试 schema 与会话")


if __name__ == "__main__":
    main()
