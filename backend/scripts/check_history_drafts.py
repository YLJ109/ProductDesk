"""历史草稿读取检查：模拟数据库结果，编译实际查询条件。"""

import importlib
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql


class HistoryDraftTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.conversations.service")
        self.repo = importlib.import_module("app.modules.conversations.repository")
        self.session = MagicMock()
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), conversation_id=uuid4())
        now = datetime.now(UTC)
        self.draft = SimpleNamespace(
            id=uuid4(),
            product_id=uuid4(),
            version=2,
            status="cancelled",
            subject="开机故障",
            description="检查电源",
            expires_at=now - timedelta(hours=1),
        )
        self.message = SimpleNamespace(
            id=uuid4(),
            request_id=uuid4(),
            position=2,
            role="assistant",
            content="草稿已整理",
            status="completed",
            created_at=now,
            updated_at=now,
            ticket_draft_id=self.draft.id,
        )
        self.patch(self.service, "require_readable_knowledge_base", None)
        self.patch(self.repo, "get_conversation", SimpleNamespace(id=self.scope["conversation_id"]))
        self.patch(self.repo, "list_messages", [self.message])

    def patch(self, obj, name, value):
        replacement = patch.object(obj, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def test_history_returns_current_state_and_expiry(self):
        query = self.patch(self.repo, "get_message_drafts", [(self.draft, "测试产品", "AIR-01", None)])
        result = self.service.list_messages(self.session, **self.scope)
        draft = result.items[0].draft
        self.assertEqual((draft.id, draft.status, draft.version), (self.draft.id, "cancelled", 2))
        self.assertEqual(draft.expires_at, self.draft.expires_at)
        self.assertEqual(draft.product_name, "测试产品")
        query.assert_called_once()
        self.session.add.assert_not_called()

    def test_confirmed_history_restores_ticket_id(self):
        self.draft.status = "confirmed"
        ticket_id = uuid4()
        self.patch(self.repo, "get_message_drafts", [(self.draft, "测试产品", "AIR-01", ticket_id)])
        result = self.service.list_messages(self.session, **self.scope)
        self.assertEqual(result.items[0].draft.ticket_id, ticket_id)

    def test_pending_history_does_not_expose_ticket_id(self):
        self.draft.status = "pending"
        self.patch(self.repo, "get_message_drafts", [(self.draft, "测试产品", "AIR-01", uuid4())])
        result = self.service.list_messages(self.session, **self.scope)
        self.assertIsNone(result.items[0].draft.ticket_id)

    def test_unavailable_draft_keeps_message(self):
        self.patch(self.repo, "get_message_drafts", [])
        result = self.service.list_messages(self.session, **self.scope)
        self.assertIsNone(result.items[0].draft)
        self.assertEqual(result.items[0].content, "草稿已整理")

    def test_empty_ids_skip_database(self):
        self.assertEqual(
            self.repo.get_message_drafts(
                self.session,
                workspace_id=self.scope["workspace_id"],
                knowledge_base_id=self.scope["knowledge_base_id"],
                user_id=self.scope["user_id"],
                draft_ids=[],
            ),
            [],
        )
        self.session.execute.assert_not_called()

    def test_query_filters_owner_scope_and_product_scope(self):
        self.session.execute.return_value.all.return_value = []
        self.repo.get_message_drafts(
            self.session,
            workspace_id=self.scope["workspace_id"],
            knowledge_base_id=self.scope["knowledge_base_id"],
            user_id=self.scope["user_id"],
            draft_ids=[self.draft.id],
        )
        sql = str(
            self.session.execute.call_args.args[0].compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
            )
        )
        for key in ("workspace_id", "knowledge_base_id", "user_id"):
            self.assertIn(str(self.scope[key]), sql)
        self.assertIn("ticket_drafts.created_by", sql)
        self.assertIn("products.workspace_id", sql)
        self.assertIn("LEFT OUTER JOIN tickets", sql)
        for field in ("workspace_id", "knowledge_base_id", "created_by"):
            self.assertIn(f"tickets.{field}", sql)
        self.assertIn(str(self.draft.id), sql)


if __name__ == "__main__":
    unittest.main(verbosity=2)
