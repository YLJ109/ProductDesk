"""超时收尾模拟检查，不调用模型、不修改真实数据库。"""

import importlib
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.conversations.service")
        self.session = MagicMock()
        self.conversation = SimpleNamespace(id=uuid4(), updated_at=None)
        self.message = SimpleNamespace(
            role="assistant",
            status="generating",
            content="已保存正文",
            created_at=datetime.now(UTC) - timedelta(seconds=3601),
            updated_at=None,
        )
        for target, name, value in (
            (self.service, "get_settings", SimpleNamespace(chat_generation_timeout_seconds=3600)),
            (self.service.repository, "get_last_message", self.message),
        ):
            replacement = patch.object(target, name, return_value=value)
            replacement.start()
            self.addCleanup(replacement.stop)

    def recover(self):
        return self.service._expire_last_reply(self.session, self.conversation)

    def test_stale_reply_fails_without_losing_saved_text(self):
        self.assertTrue(self.recover())
        self.assertEqual(self.message.status, "failed")
        self.assertEqual(self.message.content, "已保存正文")
        self.assertIsNotNone(self.conversation.updated_at)
        self.session.flush.assert_called_once()

    def test_recent_reply_is_not_expired(self):
        self.message.created_at = datetime.now(UTC) - timedelta(seconds=60)
        self.assertFalse(self.recover())
        self.assertEqual(self.message.status, "generating")
        self.session.flush.assert_not_called()

    def test_terminal_replies_are_unchanged(self):
        for state in ("completed", "stopped", "failed"):
            self.message.status = state
            self.assertFalse(self.recover())
            self.assertEqual(self.message.status, state)

    def test_empty_conversation(self):
        with patch.object(self.service.repository, "get_last_message", return_value=None):
            self.assertFalse(self.recover())

    def test_recovery_is_repeatable(self):
        self.assertTrue(self.recover())
        self.assertFalse(self.recover())
        self.session.flush.assert_called_once()

    def test_history_read_calls_recovery_under_conversation_lock(self):
        scope = dict(
            workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), conversation_id=self.conversation.id
        )
        with (
            patch.object(self.service, "require_readable_knowledge_base"),
            patch.object(self.service.repository, "get_conversation", return_value=self.conversation) as get,
            patch.object(self.service.repository, "list_messages", return_value=[]),
            patch.object(self.service.repository, "get_message_drafts", return_value=[]),
            patch.object(self.service, "_expire_last_reply", return_value=False) as expire,
        ):
            self.service.list_messages(self.session, **scope)
        self.assertTrue(get.call_args.kwargs["for_update"])
        expire.assert_called_once_with(self.session, self.conversation)


if __name__ == "__main__":
    unittest.main(verbosity=2)
