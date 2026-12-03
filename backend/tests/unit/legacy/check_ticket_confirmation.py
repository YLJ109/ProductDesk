"""确认/取消草稿模拟测试，不写真实数据库。"""

import importlib
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4


class ConfirmationTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.tickets.services.confirmation")
        self.schemas = importlib.import_module("app.modules.tickets.schemas")
        self.errors = importlib.import_module("app.modules.tickets.exceptions")
        self.session = MagicMock()
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), draft_id=uuid4())
        self.draft = SimpleNamespace(
            id=self.scope["draft_id"],
            version=1,
            status="pending",
            product_id=uuid4(),
            subject="故障",
            description="无法开机",
            evidence_ids=[],
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
        self.data = self.schemas.TicketDraftAction(version=1)
        self.patch(self.service, "require_readable_knowledge_base", None)
        self.owned = self.patch(self.service, "_get_owned_draft", self.draft)
        self.product = self.patch(
            self.service.product_repository, "get_product_by_id", SimpleNamespace(status="active")
        )
        self.parents = self.patch(self.service.document_repository, "get_parent_chunks", [])
        self.session.flush.side_effect = self.defaults

    def patch(self, obj, name, value):
        replacement = patch.object(obj, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def defaults(self):
        # 取消只更新已有草稿，不会调用 add() 创建售后单。
        if self.session.add.call_args is None:
            return
        record = self.session.add.call_args.args[0]
        record.id, record.status, record.created_at = uuid4(), "open", datetime.now(UTC)

    def confirm(self):
        return self.service.confirm_ticket_draft(self.session, self.data, **self.scope)

    def test_confirmation_creates_ticket_and_marks_draft(self):
        result = self.confirm()
        self.assertEqual(result.source_draft_id, self.draft.id)
        self.assertEqual(self.draft.status, "confirmed")
        self.assertEqual(self.session.add.call_args.args[0].created_by, self.scope["user_id"])

    def test_retry_returns_existing_ticket(self):
        first = self.confirm()
        record = self.session.add.call_args.args[0]
        self.session.scalar.return_value = record
        self.session.add.reset_mock()
        second = self.confirm()
        self.assertEqual(first.id, second.id)
        self.session.add.assert_not_called()

    def test_expired_cancelled_or_wrong_version_rejected(self):
        for changes in (
            {"expires_at": datetime.now(UTC) - timedelta(seconds=1)},
            {"status": "cancelled"},
            {"version": 2},
        ):
            previous = {key: getattr(self.draft, key) for key in changes}
            for key, value in changes.items():
                setattr(self.draft, key, value)
            with self.assertRaises(self.errors.TicketDraftConflictError):
                self.confirm()
            for key, value in previous.items():
                setattr(self.draft, key, value)
        self.session.add.assert_not_called()

    def test_invalid_evidence_rejected(self):
        self.draft.evidence_ids = [str(uuid4())]
        with self.assertRaises(self.errors.TicketDraftConflictError):
            self.confirm()
        self.session.add.assert_not_called()

    def test_cancel_is_repeatable_and_cannot_cancel_confirmed(self):
        for _ in range(2):
            self.assertEqual(
                self.service.cancel_ticket_draft(self.session, self.data, **self.scope).status, "cancelled"
            )
        self.session.add.assert_not_called()
        self.session.flush.assert_called_once()
        self.draft.status = "confirmed"
        with self.assertRaises(self.errors.TicketDraftConflictError):
            self.service.cancel_ticket_draft(self.session, self.data, **self.scope)


if __name__ == "__main__":
    unittest.main(verbosity=2)
