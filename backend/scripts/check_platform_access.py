"""平台权限离线检查；先保存本批后端教学代码，不连接真实数据库。"""

import importlib.util
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.common.web.dependencies import require_current_user
from app.db.session import get_db
from app.modules.auth.models.user import User
from app.modules.auth.schemas.auth import CurrentUserResponse


class PlatformAccessTests(unittest.TestCase):
    """验证服务端身份检查与拒绝访问，不用空间角色替代平台权限。"""

    def setUp(self):
        from app.modules.platform.router import router

        self.session = MagicMock()
        self.identity = CurrentUserResponse(id=uuid4(), email="test@example.com")
        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = lambda: self.session
        app.dependency_overrides[require_current_user] = lambda: self.identity
        self.app = app
        self.client = TestClient(app)

    def test_anonymous_is_401(self):
        def anonymous():
            raise HTTPException(status_code=401, detail="请登录")

        self.app.dependency_overrides[require_current_user] = anonymous
        self.assertEqual(self.client.get("/api/v1/platform/overview").status_code, 401)
        self.session.get.assert_not_called()

    def test_non_admin_and_unavailable_accounts_are_denied(self):
        for user in (
            None,
            SimpleNamespace(status="active", is_platform_admin=False),
            SimpleNamespace(status="disabled", is_platform_admin=True),
        ):
            self.session.get.return_value = user
            self.assertEqual(self.client.get("/api/v1/platform/overview").status_code, 403)
        self.session.execute.assert_not_called()

    def test_admin_receives_only_counts(self):
        self.session.get.return_value = SimpleNamespace(status="active", is_platform_admin=True)
        self.session.execute.return_value.one.return_value = (4, 3, 1)
        response = self.client.get("/api/v1/platform/overview")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"users_total": 4, "users_active": 3, "users_disabled": 1})
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.session.get.assert_called_once_with(User, self.identity.id, populate_existing=True)

    def test_revoked_role_is_checked_again(self):
        self.session.get.return_value = SimpleNamespace(status="active", is_platform_admin=True)
        self.session.execute.return_value.one.return_value = (4, 3, 1)
        self.assertEqual(self.client.get("/api/v1/platform/overview").status_code, 200)
        self.session.get.return_value = SimpleNamespace(status="active", is_platform_admin=False)
        self.assertEqual(self.client.get("/api/v1/platform/overview").status_code, 403)

    def test_model_has_permission_and_session_constraint(self):
        self.assertIn("is_platform_admin", User.__table__.columns)
        self.assertIn("ck_users_session_version", {item.name for item in User.__table__.constraints})


if __name__ == "__main__":
    if importlib.util.find_spec("app.modules.platform.router") is None:
        raise SystemExit("待保存：请先完成本批 User 模型与 app/modules/platform/router.py，再运行此检查。")
    unittest.main()
