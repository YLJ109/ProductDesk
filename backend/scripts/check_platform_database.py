"""仅供 productdesk-p8 隔离容器运行的平台权限数据库验收。"""

import os
import subprocess
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.modules.auth.models.user import User
from app.modules.auth.repositories import sessions
from app.modules.platform.router import router


def main() -> None:
    """真实 PostgreSQL/Redis；测试账号事务回滚，只删除本次生成的会话。"""
    settings = get_settings()
    if os.getenv("PLATFORM_TEST_ISOLATED") != "1" or settings.db_host != "postgres":
        raise SystemExit("只能通过指定的 productdesk-p8 隔离容器运行，禁止连接开发数据库。")
    subprocess.run(["alembic", "upgrade", "head"], check=True)
    tokens = []
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                baseline = session.scalar(select(func.count(User.id)))
                ordinary = User(email=f"p8-user-{uuid4().hex}@example.com", password_hash="test-only")
                admin = User(
                    email=f"p8-admin-{uuid4().hex}@example.com", password_hash="test-only", is_platform_admin=True
                )
                session.add_all([ordinary, admin])
                session.commit()
                assert ordinary.is_platform_admin is False
                identities = [ordinary.id, admin.id]
                for user in (ordinary, admin):
                    tokens.append(sessions.create_session(redis_client, user.id, user.session_version, ttl_seconds=120))

                def database():
                    yield session

                app = FastAPI()
                app.include_router(router, prefix="/api/v1")
                app.dependency_overrides[get_db] = database
                with TestClient(app) as client:
                    path = "/api/v1/platform/overview"
                    assert client.get(path).status_code == 401
                    client.cookies.set(settings.session_cookie_name, tokens[0])
                    assert client.get(path).status_code == 403
                    client.cookies.set(settings.session_cookie_name, tokens[1])
                    response = client.get(path)
                    assert response.status_code == 200, response.text
                    assert response.json()["users_total"] == baseline + 2
                    assert set(response.json()) == {"users_total", "users_active", "users_disabled"}
                    assert response.headers["cache-control"] == "no-store"
                    admin.is_platform_admin = False
                    session.commit()
                    assert client.get(path).status_code == 403
                    admin.is_platform_admin = True
                    admin.status = "disabled"
                    session.commit()
                    assert client.get(path).status_code == 401
                    admin.status = "active"
                    admin.session_version += 1
                    session.commit()
                    assert client.get(path).status_code == 401
                print("PASS: 迁移、默认无权限、未登录、普通账号、管理员、撤权、禁用、会话版本失效")
        finally:
            transaction.rollback()
            for token in tokens:
                sessions.delete_session(redis_client, token)
        with Session(bind=connection) as verification:
            assert verification.scalar(select(func.count(User.id)).where(User.id.in_(identities))) == 0
        print("PASS: 本次测试账号已回滚，测试会话已删除")


if __name__ == "__main__":
    main()
