"""平台元数据接口离线检查，不连接真实数据库。"""

import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.common.web.dependencies import require_current_user
from app.db.session import get_db
from app.modules.platform import router as platform


class MetadataTests(unittest.TestCase):
    """验证分页边界、平台授权与输出字段白名单。"""

    def setUp(self):
        self.session = MagicMock()
        self.session.get.return_value = SimpleNamespace(status="active", is_platform_admin=True)
        self.session.scalar.return_value = 1
        self.app = FastAPI()
        self.app.include_router(platform.router, prefix="/api/v1")
        self.app.dependency_overrides[get_db] = lambda: self.session
        self.app.dependency_overrides[require_current_user] = lambda: SimpleNamespace(id=uuid4())
        self.client = TestClient(self.app)

    def test_workspace_fields(self):
        self.session.scalars.return_value.all.return_value = [
            SimpleNamespace(
                id=uuid4(),
                name="测试空间",
                owner_id=uuid4(),
                status="active",
                created_at=datetime.now(UTC),
                secret="must-not-leak",
            )
        ]
        response = self.client.get("/api/v1/platform/workspaces")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()["items"][0]), {"id", "name", "owner_id", "status", "created_at"})
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_task_fields_and_kinds(self):
        now = datetime.now(UTC)
        self.session.scalars.return_value.all.return_value = [
            SimpleNamespace(
                id=uuid4(),
                workspace_id=uuid4(),
                status="running",
                created_at=now,
                updated_at=now,
                conversation_id=uuid4(),
                document_version_id=uuid4(),
                error_code="private-detail",
            )
        ]
        for kind in ("document", "agent"):
            response = self.client.get(f"/api/v1/platform/tasks?kind={kind}")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["kind"], kind)
            self.assertEqual(
                set(response.json()["items"][0]), {"id", "workspace_id", "status", "created_at", "updated_at"}
            )

    def test_invalid_query(self):
        for path in ("workspaces?page=0", "tasks?page_size=101", "tasks?kind=unknown"):
            self.assertEqual(self.client.get("/api/v1/platform/" + path).status_code, 422)

    def test_non_admin_is_denied(self):
        self.session.get.return_value.is_platform_admin = False
        for path in ("workspaces", "tasks"):
            self.assertEqual(self.client.get("/api/v1/platform/" + path).status_code, 403)
        self.session.scalar.assert_not_called()

    def test_anonymous_is_denied(self):
        def anonymous():
            raise HTTPException(status_code=401, detail="请登录")

        self.app.dependency_overrides[require_current_user] = anonymous
        self.assertEqual(self.client.get("/api/v1/platform/tasks").status_code, 401)


if __name__ == "__main__":
    if not hasattr(platform, "list_platform_tasks"):
        raise SystemExit("待保存：请先追加平台空间与任务元数据接口。")
    unittest.main()
