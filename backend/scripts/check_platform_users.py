"""平台账号启停离线规则检查；真实并发与认证另行验收。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.modules.platform import service


class UserStatusTests(unittest.TestCase):
    """不连接真实数据库、不修改真实账号。"""

    def setUp(self):
        self.actor = SimpleNamespace(id=uuid4(), status="active", is_platform_admin=True)
        self.target = SimpleNamespace(id=uuid4(), status="active", is_platform_admin=False, session_version=3)
        self.session = MagicMock()
        self.session.scalars.return_value.all.return_value = [self.actor, self.target]

    def change(self, **changes):
        args = dict(status="disabled", expected_version=3, reason="离职停用")
        args.update(changes)
        return service.change_user_status(self.session, self.actor.id, self.target.id, **args)

    def test_disable_and_audit(self):
        result = self.change()
        self.assertEqual(result.status, "disabled")
        self.assertEqual(result.session_version, 4)
        audit = self.session.add.call_args.args[0]
        self.assertEqual(audit.actor_id, self.actor.id)
        self.assertEqual(audit.target_user_id, self.target.id)
        self.assertEqual(audit.changes, {"status": {"before": "active", "after": "disabled"}})

    def test_revoked_actor_denied(self):
        self.actor.is_platform_admin = False
        with self.assertRaises(PermissionError):
            self.change()
        self.session.add.assert_not_called()

    def test_protect_admin_and_self(self):
        self.target.is_platform_admin = True
        with self.assertRaises(ValueError):
            self.change()
        self.target = self.actor
        with self.assertRaises(ValueError):
            self.change()
        self.session.add.assert_not_called()

    def test_stale_version_denied(self):
        with self.assertRaises(ValueError):
            self.change(expected_version=2)
        self.assertEqual(self.target.status, "active")

    def test_unchanged_status_does_not_invalidate_sessions(self):
        self.change(status="active")
        self.assertEqual(self.target.session_version, 3)
        self.session.add.assert_not_called()

    def test_enable_invalidates_previous_sessions(self):
        self.target.status = "disabled"
        self.change(status="active")
        self.assertEqual(self.target.session_version, 4)

    def test_invalid_input_and_missing_target(self):
        for args in ({"reason": " "}, {"status": "unknown"}, {"expected_version": 0}):
            with self.assertRaises(ValueError):
                self.change(**args)
        self.session.scalars.return_value.all.return_value = [self.actor]
        with self.assertRaises(LookupError):
            self.change()


if __name__ == "__main__":
    if not hasattr(service, "change_user_status"):
        raise SystemExit("待保存：请先追加本批 change_user_status 服务和平台账号接口。")
    unittest.main()
