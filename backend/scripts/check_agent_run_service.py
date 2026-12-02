"""P7 执行记录 Service 模拟检查；不连接数据库或模型。"""

import importlib
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.modules.agent.schemas import AgentRunCreate
from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError


class RunServiceTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.agent.run_service")
        self.errors = importlib.import_module("app.modules.agent.exceptions")
        self.session = MagicMock()
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), conversation_id=uuid4())
        self.data = AgentRunCreate(request_id=uuid4())
        now = datetime.now(UTC)
        self.run = SimpleNamespace(
            id=uuid4(),
            conversation_id=self.scope["conversation_id"],
            request_id=self.data.request_id,
            status="pending",
            graph_version=1,
            ticket_draft_id=None,
            draft_version=None,
            error_code=None,
            expires_at=None,
            created_at=now,
            updated_at=now,
        )
        self.access = self.mock(self.service, "require_readable_knowledge_base", None)
        self.conversation = self.mock(
            self.service.conversation_repository, "get_conversation", SimpleNamespace(mode="agent")
        )
        self.existing = self.mock(self.service.repository, "get_request_run", None)
        self.active = self.mock(self.service.repository, "get_active_run", None)
        self.lookup = self.mock(self.service.repository, "get_run", self.run)
        self.session.flush.side_effect = self.defaults

    def mock(self, obj, name, value):
        replacement = patch.object(obj, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def defaults(self):
        if self.session.add.call_args:
            record = self.session.add.call_args.args[0]
            for key in ("id", "status", "graph_version", "created_at", "updated_at"):
                if getattr(record, key, None) is None:
                    setattr(record, key, getattr(self.run, key))

    def test_create_uses_server_scope(self):
        result = self.service.create_run(self.session, self.data, **self.scope)
        record = self.session.add.call_args.args[0]
        self.assertEqual(
            (record.workspace_id, record.knowledge_base_id, record.created_by),
            (self.scope["workspace_id"], self.scope["knowledge_base_id"], self.scope["user_id"]),
        )
        self.assertEqual(result.request_id, self.data.request_id)
        self.assertTrue(self.conversation.call_args.kwargs["for_update"])

    def test_duplicate_returns_existing_without_inserting(self):
        self.existing.return_value = self.run
        result = self.service.create_run(self.session, self.data, **self.scope)
        self.assertEqual(result.id, self.run.id)
        self.active.assert_called_once_with(self.session, **self.scope)
        self.session.add.assert_not_called()
        self.session.add.assert_not_called()

    def test_another_active_run_rejects_new_request(self):
        self.active.return_value = self.run
        with self.assertRaises(self.errors.AgentRunConflictError):
            self.service.create_run(self.session, self.data, **self.scope)
        self.session.add.assert_not_called()

    def test_access_denied_prevents_run_query(self):
        self.access.side_effect = KnowledgeBaseNotFoundError("不可访问")
        with self.assertRaises(KnowledgeBaseNotFoundError):
            self.service.create_run(self.session, self.data, **self.scope)
        self.existing.assert_not_called()
        self.session.add.assert_not_called()

    def test_knowledge_mode_is_rejected(self):
        self.conversation.return_value.mode = "knowledge"
        with self.assertRaises(self.errors.AgentRunConflictError):
            self.service.create_run(self.session, self.data, **self.scope)
        self.existing.assert_not_called()

    def test_missing_run_uses_safe_not_found(self):
        self.lookup.return_value = None
        with self.assertRaises(self.errors.AgentRunNotFoundError):
            self.service.get_run(self.session, run_id=uuid4(), **self.scope)

    def test_get_rechecks_scope(self):
        self.service.get_run(self.session, run_id=self.run.id, **self.scope)
        self.access.assert_called_once()
        self.assertEqual({key: self.lookup.call_args.kwargs[key] for key in self.scope}, self.scope)

    def test_claim_locks_and_changes_only_pending(self):
        result = self.service.claim_run(self.session, run_id=self.run.id, **self.scope)
        self.assertEqual(result.status, "running")
        self.assertTrue(self.lookup.call_args.kwargs["for_update"])
        self.assertTrue(self.conversation.call_args.kwargs["for_update"])

    def test_claim_rejects_non_pending_states(self):
        for status in ("running", "waiting", "completed", "failed", "cancelled", "expired"):
            self.run.status = status
            with self.subTest(status=status), self.assertRaises(self.errors.AgentRunConflictError):
                self.service.claim_run(self.session, run_id=self.run.id, **self.scope)
            self.assertEqual(self.run.status, status)

    def test_claim_rejects_expiry_and_incompatible_graph(self):
        self.run.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with self.assertRaises(self.errors.AgentRunConflictError):
            self.service.claim_run(self.session, run_id=self.run.id, **self.scope)
        self.run.expires_at = None
        self.run.graph_version = 2
        with self.assertRaises(self.errors.AgentRunConflictError):
            self.service.claim_run(self.session, run_id=self.run.id, **self.scope)
        self.assertEqual(self.run.status, "pending")


def main():
    backend = Path(__file__).resolve().parents[1]
    if not all((backend / f"app/modules/agent/{name}.py").is_file() for name in ("repository", "run_service")):
        raise SystemExit("请先保存本轮 repository.py、run_service.py，并追加两个执行异常；当前未验证业务实现。")
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RunServiceTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("通过：执行创建、读取、领取的模拟检查；不代表数据库并发或检查点恢复已验证")


if __name__ == "__main__":
    main()
