"""成员审计教学批次检查；业务保存后验证，不连接数据库。"""

import unittest
from datetime import UTC, datetime
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.workspaces.schemas.workspace import WorkspaceMemberRoleUpdate
from app.modules.workspaces.services import workspace as service


class WorkspaceAuditTests(unittest.TestCase):
    """覆盖真实服务接线、无变化和审计异常传播；不冒充数据库回滚验收。"""

    def setUp(self):
        self.session = MagicMock()
        self.workspace_id, self.actor_id, self.target_id = uuid4(), uuid4(), uuid4()
        self.scope = dict(workspace_id=self.workspace_id, user_id=self.actor_id, target_user_id=self.target_id)
        self.target = SimpleNamespace(role="member", status="active", created_at=datetime.now(UTC))
        fixtures = [
            patch.object(service, "lock_active_workspace", return_value=SimpleNamespace(owner_id=self.actor_id)),
            patch.object(service, "require_workspace_member", return_value=SimpleNamespace(role="owner")),
            patch.object(service, "require_workspace_manager", return_value=SimpleNamespace(role="owner")),
            patch.object(service.workspace_repository, "get_active_membership", return_value=self.target),
            patch.object(service.workspace_repository, "update_member_role", return_value=self.target_id),
            patch.object(service.workspace_repository, "remove_member", return_value=self.target_id),
            patch.object(
                service.user_repository, "get_user_by_id", return_value=SimpleNamespace(email="test@example.com")
            ),
        ]
        for fixture in fixtures:
            fixture.start()
            self.addCleanup(fixture.stop)

    def test_role_change(self):
        service.update_member_role(self.session, WorkspaceMemberRoleUpdate(role="admin"), **self.scope)
        record = self.session.add.call_args.args[0]
        self.assertEqual(record.action, "member.role_changed")
        self.assertEqual(record.changes, {"role": {"before": "member", "after": "admin"}})
        self.assertEqual(
            (record.workspace_id, record.actor_id, record.target_id), (self.workspace_id, self.actor_id, self.target_id)
        )
        self.session.commit.assert_not_called()

    def test_same_role_has_no_audit(self):
        service.update_member_role(self.session, WorkspaceMemberRoleUpdate(role="member"), **self.scope)
        self.session.add.assert_not_called()

    def test_remove(self):
        service.remove_member(self.session, **self.scope)
        record = self.session.add.call_args.args[0]
        self.assertEqual(record.action, "member.removed")
        self.assertEqual(record.changes, {"status": {"before": "active", "after": "removed"}})

    def test_audit_failure_leaves_transaction_with_error(self):
        self.session.flush.side_effect = RuntimeError("audit write failed")
        with self.assertRaisesRegex(RuntimeError, "audit write failed"):
            service.remove_member(self.session, **self.scope)
        self.assertIs(self.session.begin.return_value.__exit__.call_args.args[0], RuntimeError)


if __name__ == "__main__":
    if find_spec("app.modules.workspaces.models.audit") is None:
        raise SystemExit("待保存：成员审计业务代码尚未保存，未执行功能验收。")
    unittest.main()
