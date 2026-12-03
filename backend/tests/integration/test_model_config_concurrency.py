"""双管理员首次配置并发；只创建本轮随机schema。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.auth.models.user import User
from app.modules.platform.model_config import save_configuration
from app.modules.platform.models import ModelConfiguration, PlatformAuditLog
from app.modules.platform.schemas import ModelConfigurationWrite
from tests.integration.test_business_audit import isolated as isolated

pytestmark = pytest.mark.integration


def test_two_admins_first_save_returns_one_conflict(isolated):
    """不同管理员行锁不互斥，单例事务锁必须保证一次成功一次版本冲突。"""
    engine, _ = isolated
    admins = [uuid4(), uuid4()]
    with Session(engine) as session, session.begin():
        session.add_all(
            [
                User(id=uid, email=f"{uid}@example.invalid", password_hash="fixture", is_platform_admin=True)
                for uid in admins
            ]
        )
    payload = ModelConfigurationWrite(
        expected_version=0,
        active_provider="ollama",
        cloud={},
        local={"base_url": "http://127.0.0.1:11434/v1", "model": "isolated"},
        reason="并发首写验收",
    )
    barrier = Barrier(2, timeout=5)

    def save(uid):
        with Session(engine) as session:
            barrier.wait()
            try:
                return save_configuration(session, uid, payload).version
            except RuntimeError as error:
                assert "配置已变化" in str(error)
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(save, admins))
    assert results.count(1) == 1 and results.count("conflict") == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(ModelConfiguration)) == 1
        assert session.scalar(select(func.count()).select_from(PlatformAuditLog)) == 1
