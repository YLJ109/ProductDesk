"""对话业务模拟检查：不连接数据库、不调用模型。"""

import importlib
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from sqlalchemy.dialects import postgresql


class ConversationTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.conversations.service")
        self.repo = importlib.import_module("app.modules.conversations.repository")
        self.schemas = importlib.import_module("app.modules.conversations.schemas")
        self.errors = importlib.import_module("app.modules.conversations.exceptions")
        self.ids = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4())
        self.session = MagicMock()
        self.now = datetime.now(UTC)
        replacement = patch.object(self.service, "require_readable_knowledge_base")
        self.permission = replacement.start()
        self.addCleanup(replacement.stop)

    def sql(self, statement):
        return str(statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))

    def test_create_uses_authenticated_scope(self):
        def defaults():
            record = self.session.add.call_args.args[0]
            record.id, record.created_at, record.updated_at = uuid4(), self.now, self.now

        self.session.flush.side_effect = defaults
        result = self.service.create_conversation(
            self.session, self.schemas.ConversationCreate(mode="agent"), **self.ids
        )
        record = self.session.add.call_args.args[0]
        self.assertEqual(record.created_by, self.ids["user_id"])
        self.assertEqual(result.workspace_id, self.ids["workspace_id"])
        self.assertEqual(result.knowledge_base_id, self.ids["knowledge_base_id"])
        self.permission.assert_called_once_with(self.session, **self.ids)
        self.session.begin.assert_called_once()

    def test_permission_denied_before_write_or_read(self):
        from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError

        self.permission.side_effect = KnowledgeBaseNotFoundError("不可访问")
        calls = (
            lambda: self.service.create_conversation(
                self.session, self.schemas.ConversationCreate(mode="agent"), **self.ids
            ),
            lambda: self.service.list_conversations(self.session, mode="agent", **self.ids),
            lambda: self.service.list_messages(self.session, conversation_id=uuid4(), **self.ids),
        )
        for call in calls:
            with self.assertRaises(KnowledgeBaseNotFoundError):
                call()
        self.session.add.assert_not_called()
        self.session.scalar.assert_not_called()
        self.session.scalars.assert_not_called()

    def test_list_filters_count_and_rows(self):
        self.session.scalar.return_value = 0
        self.session.scalars.return_value.all.return_value = []
        result = self.service.list_conversations(self.session, mode="knowledge", page=2, page_size=10, **self.ids)
        statements = [self.session.scalar.call_args.args[0], self.session.scalars.call_args.args[0]]
        for statement in statements:
            sql = self.sql(statement)
            for key, column in (
                ("user_id", "created_by"),
                ("workspace_id", "workspace_id"),
                ("knowledge_base_id", "knowledge_base_id"),
            ):
                self.assertIn(f"conversations.{column} = '{self.ids[key]}'", sql)
            self.assertIn("conversations.mode = 'knowledge'", sql)
        rows_sql = self.sql(statements[1])
        self.assertIn("LIMIT 10 OFFSET 10", rows_sql)
        self.assertIn("conversations.updated_at DESC, conversations.id DESC", rows_sql)
        self.assertEqual((result.total, result.page, result.items), (0, 2, []))

    def test_missing_or_unowned_conversation_reads_no_messages(self):
        self.session.scalar.return_value = None
        conversation_id = uuid4()
        with self.assertRaises(self.errors.ConversationNotFoundError):
            self.service.list_messages(self.session, conversation_id=conversation_id, **self.ids)
        sql = self.sql(self.session.scalar.call_args.args[0])
        for value in (*self.ids.values(), conversation_id):
            self.assertIn(str(value), sql)
        self.session.scalars.assert_not_called()

    def test_message_cursor_and_extra_row(self):
        conversation_id = uuid4()
        rows = [
            SimpleNamespace(
                id=uuid4(),
                request_id=uuid4(),
                position=position,
                role="assistant",
                content="# 部分回答",
                status="stopped",
                created_at=self.now,
                updated_at=self.now,
            )
            for position in (4, 5, 6)
        ]
        # 两次 scalar 查询分别返回对话、最后一条消息，不能共用同一个对象。
        self.session.scalar.side_effect = [SimpleNamespace(id=conversation_id), rows[-1]]
        self.session.scalars.return_value.all.return_value = rows
        result = self.service.list_messages(
            self.session, conversation_id=conversation_id, after_position=3, limit=2, **self.ids
        )
        self.assertTrue(result.has_more)
        self.assertEqual([item.position for item in result.items], [4, 5])
        sql = self.sql(self.session.scalars.call_args.args[0])
        self.assertIn(str(conversation_id), sql)
        self.assertIn("conversation_messages.position > 3", sql)
        self.assertIn("ORDER BY conversation_messages.position", sql)
        self.assertIn("LIMIT 3", sql)

    def test_invalid_pagination_does_not_query(self):
        for values in ({"page": 0}, {"page_size": 101}):
            with self.assertRaises(ValueError):
                self.service.list_conversations(self.session, mode="agent", **self.ids, **values)
        for values in ({"after_position": -1}, {"limit": 0}):
            with self.assertRaises(ValueError):
                self.service.list_messages(self.session, conversation_id=uuid4(), **self.ids, **values)
        self.session.scalar.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
