"""回答收尾模拟测试，不连接数据库或模型。"""

import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4


class FinishTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.conversations.service")
        self.errors = importlib.import_module("app.modules.conversations.exceptions")
        self.session = MagicMock()
        self.scope = dict(
            workspace_id=uuid4(),
            knowledge_base_id=uuid4(),
            user_id=uuid4(),
            conversation_id=uuid4(),
            request_id=uuid4(),
        )
        self.conversation = SimpleNamespace(id=self.scope["conversation_id"], updated_at=None)
        self.message = SimpleNamespace(id=uuid4(), role="assistant", status="generating", content="", updated_at=None)
        self.get = self.mock("get_conversation", self.conversation)
        self.messages = self.mock("get_request_messages", [SimpleNamespace(role="user"), self.message])

    def mock(self, name, value):
        replacement = patch.object(self.service.repository, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def finish(self, status="completed", content="完整回答"):
        return self.service.finish_turn(self.session, **self.scope, status=status, content=content)

    def test_completed_reply_and_scope(self):
        self.assertTrue(self.finish())
        self.assertEqual((self.message.status, self.message.content), ("completed", "完整回答"))
        expected = {key: value for key, value in self.scope.items() if key != "request_id"}
        self.get.assert_called_once_with(self.session, **expected, for_update=True)
        self.messages.assert_called_once_with(
            self.session, conversation_id=self.conversation.id, request_id=self.scope["request_id"]
        )
        self.assertIsNotNone(self.conversation.updated_at)
        self.session.begin.assert_called_once()

    def test_stop_keeps_partial_markdown(self):
        self.assertTrue(self.finish("stopped", "## 步骤\n已生成一半"))
        self.assertEqual(self.message.content, "## 步骤\n已生成一半")
        self.assertEqual(self.message.status, "stopped")

    def test_failed_reply_can_keep_partial_content(self):
        self.assertTrue(self.finish("failed", "已有正文"))
        self.assertEqual(self.message.content, "已有正文")

    def test_late_results_cannot_overwrite_terminal_reply(self):
        for status in ("completed", "stopped", "failed"):
            self.message.status, self.message.content = status, "已保存正文"
            self.assertFalse(self.finish(content="迟到结果"))
            self.assertEqual((self.message.status, self.message.content), (status, "已保存正文"))

    def test_missing_conversation_or_reply(self):
        self.get.return_value = None
        with self.assertRaises(self.errors.ConversationNotFoundError):
            self.finish()
        self.get.return_value = self.conversation
        self.messages.return_value = []
        with self.assertRaises(self.errors.ConversationConflictError):
            self.finish()

    def test_draft_reference_is_scope_checked(self):
        draft_id = uuid4()
        self.session.scalar.return_value = draft_id
        result = self.service.finish_turn(
            self.session, **self.scope, status="completed", content="草稿已保存", ticket_draft_id=draft_id
        )
        self.assertTrue(result)
        self.assertEqual(self.message.ticket_draft_id, draft_id)
        from sqlalchemy.dialects import postgresql

        sql = str(
            self.session.scalar.call_args.args[0].compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
            )
        )
        for key in ("workspace_id", "knowledge_base_id", "user_id"):
            self.assertIn(str(self.scope[key]), sql)
        self.assertIn(str(draft_id), sql)

    def test_foreign_draft_is_rejected(self):
        self.session.scalar.return_value = None
        with self.assertRaises(self.errors.ConversationConflictError):
            self.service.finish_turn(
                self.session, **self.scope, status="completed", content="草稿", ticket_draft_id=uuid4()
            )
        self.assertEqual(self.message.status, "generating")

    def test_invalid_status_rejected(self):
        with self.assertRaises(ValueError):
            self.finish("generating")
        self.get.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
