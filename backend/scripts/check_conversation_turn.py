"""发送准备阶段的模拟测试，不连接数据库或模型。"""

import importlib
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4


class TurnTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.conversations.service")
        self.schemas = importlib.import_module("app.modules.conversations.schemas")
        self.errors = importlib.import_module("app.modules.conversations.exceptions")
        self.session = MagicMock()
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), conversation_id=uuid4())
        self.data = self.schemas.MessageCreate(request_id=uuid4(), content="如何上传文档？")
        self.now = datetime.now(UTC)
        self.conversation = SimpleNamespace(
            id=self.scope["conversation_id"], mode="knowledge", title="新对话", product_id=None
        )
        self.permission = self.mock(self.service, "require_readable_knowledge_base", None)
        self.get = self.mock(self.service.repository, "get_conversation", self.conversation)
        self.existing = self.mock(self.service.repository, "get_request_messages", [])
        self.last = self.mock(self.service.repository, "get_last_message", None)
        self.session.flush.side_effect = self.defaults

    def mock(self, obj, name, value):
        replacement = patch.object(obj, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def defaults(self):
        for record in self.session.add_all.call_args.args[0]:
            record.id, record.created_at, record.updated_at = uuid4(), self.now, self.now
            record.execution_trace = {}

    def start(self):
        return self.service.start_turn(self.session, self.data, **self.scope)

    def test_new_turn_saves_pair(self):
        result = self.start()
        records = self.session.add_all.call_args.args[0]
        self.assertEqual(
            [(r.role, r.position, r.status) for r in records],
            [("user", 1, "completed"), ("assistant", 2, "generating")],
        )
        self.assertEqual({r.request_id for r in records}, {self.data.request_id})
        self.assertEqual({r.conversation_id for r in records}, {self.scope["conversation_id"]})
        self.assertTrue(result.created)
        self.assertTrue(self.get.call_args.kwargs["for_update"])
        self.get.assert_called_once()
        self.assertEqual(self.conversation.title, self.data.content)
        self.session.begin.assert_called_once()

    def test_retry_reuses_messages(self):
        original = self.start()
        self.existing.return_value = self.session.add_all.call_args.args[0]
        self.session.add_all.reset_mock()
        result = self.start()
        self.assertFalse(result.created)
        self.assertEqual(result.assistant_message.id, original.assistant_message.id)
        self.session.add_all.assert_not_called()

    def test_same_request_cannot_change_content(self):
        self.start()
        self.existing.return_value = self.session.add_all.call_args.args[0]
        self.data = self.schemas.MessageCreate(request_id=self.data.request_id, content="另一个问题")
        with self.assertRaises(self.errors.ConversationConflictError):
            self.start()

    def test_busy_conversation_rejects_new_turn(self):
        self.last.return_value = SimpleNamespace(position=2, status="generating", created_at=self.now)
        with self.assertRaises(self.errors.ConversationConflictError):
            self.start()
        self.session.add_all.assert_not_called()

    def test_positions_continue_after_stopped_reply(self):
        self.last.return_value = SimpleNamespace(position=8, status="stopped")
        result = self.start()
        self.assertEqual((result.user_message.position, result.assistant_message.position), (9, 10))

    def test_missing_conversation_writes_nothing(self):
        self.get.return_value = None
        with self.assertRaises(self.errors.ConversationNotFoundError):
            self.start()
        self.session.add_all.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
