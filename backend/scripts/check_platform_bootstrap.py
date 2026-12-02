"""初始化服务离线边界检查，不连接数据库或修改账号。"""

import importlib.util
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4


class BootstrapTests(unittest.TestCase):
    """覆盖拒绝条件与授权、审计写入契约；事务并发另做真实库验收。"""

    def setUp(self):
        from app.modules.platform.service import bootstrap_admin

        self.bootstrap = bootstrap_admin
        self.session = MagicMock()
        self.user_id = uuid4()
        self.session.scalar.return_value = None

    def test_reason_required_before_transaction(self):
        for reason in (" ", "a" * 501):
            with self.assertRaises(ValueError):
                self.bootstrap(self.session, self.user_id, reason)
        self.session.begin.assert_not_called()

    def test_existing_admin_prevents_bootstrap(self):
        self.session.scalar.return_value = uuid4()
        with self.assertRaises(ValueError):
            self.bootstrap(self.session, self.user_id, "首次部署")
        self.session.get.assert_not_called()
        self.session.add.assert_not_called()

    def test_unavailable_accounts_rejected(self):
        for user in (None, SimpleNamespace(status="disabled"), SimpleNamespace(status="active", password_hash=None)):
            self.session.get.return_value = user
            with self.assertRaises(ValueError):
                self.bootstrap(self.session, self.user_id, "首次部署")
        self.session.add.assert_not_called()

    def test_grant_revokes_old_session_and_records_audit(self):
        user = SimpleNamespace(status="active", password_hash="test", is_platform_admin=False, session_version=2)
        self.session.get.return_value = user
        self.bootstrap(self.session, self.user_id, " 首次部署 ")
        self.assertTrue(user.is_platform_admin)
        self.assertEqual(user.session_version, 3)
        audit = self.session.add.call_args.args[0]
        self.assertEqual(audit.target_user_id, self.user_id)
        self.assertIsNone(audit.actor_id)
        self.assertEqual(audit.action, "platform.bootstrap")
        self.assertEqual(audit.reason, "首次部署")
        self.assertEqual(audit.changes, {"is_platform_admin": {"before": False, "after": True}})
        self.session.flush.assert_called_once()


if __name__ == "__main__":
    if importlib.util.find_spec("app.modules.platform") is None:
        raise SystemExit("待保存：请先完成 platform 模块模型与服务代码。")
    unittest.main()
