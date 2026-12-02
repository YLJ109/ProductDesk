"""平台审计查询离线检查；业务代码保存后运行。"""

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.web.dependencies import require_current_user
from app.db.session import get_db
from app.modules.platform.router import router


class AuditTests(unittest.TestCase):
    """检查真实路由、服务、仓储调用以及输出边界，数据库使用替身。"""

    def setUp(self):
        self.session = MagicMock()
        self.session.get.return_value = SimpleNamespace(status="active", is_platform_admin=True)
        self.session.scalar.return_value = 1
        self.record = SimpleNamespace(
            id=uuid4(),
            actor_id=None,
            target_user_id=uuid4(),
            action="platform.bootstrap",
            reason="初始化验收",
            changes={"is_platform_admin": {"before": False, "after": True}},
            created_at=datetime.now(UTC),
            secret="must-not-leak",
        )
        self.session.scalars.return_value.all.return_value = [self.record]
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: self.session
        app.dependency_overrides[require_current_user] = lambda: SimpleNamespace(id=uuid4())
        self.client = TestClient(app)

    def test_fields_and_system_actor(self):
        response = self.client.get("/api/v1/platform/audits")
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()["items"][0]
        self.assertEqual(set(item), {"id", "actor_id", "target_user_id", "action", "reason", "created_at"})
        self.assertIsNone(item["actor_id"])
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_pagination(self):
        response = self.client.get("/api/v1/platform/audits?page=3&page_size=10")
        self.assertEqual(response.status_code, 200, response.text)
        query = self.session.scalars.call_args.args[0]
        params = query.compile().params.values()
        self.assertIn(20, params)
        self.assertIn(10, params)

    def test_invalid_page(self):
        for query in ("page=0", "page_size=101", "page_size=0"):
            self.assertEqual(self.client.get("/api/v1/platform/audits?" + query).status_code, 422)
        self.session.scalars.assert_not_called()

    def test_forbidden(self):
        self.session.get.return_value.is_platform_admin = False
        self.assertEqual(self.client.get("/api/v1/platform/audits").status_code, 403)
        self.session.scalars.assert_not_called()

    def test_empty_and_read_only(self):
        self.session.scalar.return_value = 0
        self.session.scalars.return_value.all.return_value = []
        response = self.client.get("/api/v1/platform/audits")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"items": [], "total": 0})
        self.assertEqual(self.client.delete("/api/v1/platform/audits").status_code, 405)
        self.session.add.assert_not_called()


if __name__ == "__main__":
    if not any(route.path == "/platform/audits" for route in router.routes):
        raise SystemExit("待保存：本批 /platform/audits 业务代码尚未接入，未执行功能验收。")
    unittest.main()
