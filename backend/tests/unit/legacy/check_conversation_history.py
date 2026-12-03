"""历史上下文模拟检查，不连接真实数据库或模型。"""

import importlib
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.conversations.service")
        self.session = MagicMock()
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), conversation_id=uuid4())
        self.permission = self.mock(self.service, "require_readable_knowledge_base", None)
        self.conversation = self.mock(
            self.service.repository, "get_conversation", MagicMock(id=self.scope["conversation_id"])
        )
        self.rows = self.mock(
            self.service.repository, "get_history_pairs", [("最近问题", "最近回答"), ("较早问题", "较早回答")]
        )

    def mock(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def load(self, **kwargs):
        return self.service.prepare_history(self.session, **self.scope, before_position=9, **kwargs)

    def test_chronological_order(self):
        self.assertEqual(
            self.load(max_rounds=2, max_chars=100),
            [("human", "较早问题"), ("ai", "较早回答"), ("human", "最近问题"), ("ai", "最近回答")],
        )
        self.permission.assert_called_once()
        self.rows.assert_called_once_with(
            self.session, conversation_id=self.scope["conversation_id"], before_position=9, limit=2
        )

    def test_budget_keeps_whole_recent_pair(self):
        self.assertEqual(self.load(max_rounds=2, max_chars=8), [("human", "最近问题"), ("ai", "最近回答")])
        self.assertEqual(self.load(max_rounds=2, max_chars=3), [])

    def test_missing_conversation(self):
        from app.modules.conversations.exceptions import ConversationNotFoundError

        self.conversation.return_value = None
        with self.assertRaises(ConversationNotFoundError):
            self.load(max_rounds=2, max_chars=100)
        self.rows.assert_not_called()

    def test_invalid_budget(self):
        with self.assertRaises(ValueError):
            self.load(max_rounds=0, max_chars=100)
        self.permission.assert_not_called()

    def test_query_requires_complete_pair_and_boundary(self):
        # 调用未被模拟替换的仓储函数，检查实际 SQL。
        function = self.repository_function
        self.session.execute.return_value.all.return_value = []
        function(self.session, conversation_id=self.scope["conversation_id"], before_position=9, limit=2)
        sql = str(
            self.session.execute.call_args.args[0].compile(
                dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
            )
        )
        for fragment in ("request_id", "'completed'", "'user'", "'assistant'", "< 9", "LIMIT 2", "DESC"):
            self.assertIn(fragment, sql)
        self.assertIn(str(self.scope["conversation_id"]), sql)

    @classmethod
    def setUpClass(cls):
        repository = importlib.import_module("app.modules.conversations.repository")
        cls.repository_function = staticmethod(repository.get_history_pairs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
