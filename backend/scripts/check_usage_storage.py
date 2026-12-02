"""模型用量持久化契约检查，不连接业务数据库。"""

import importlib.util
import inspect
import unittest
from unittest.mock import MagicMock
from uuid import uuid4

from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

from app.modules.conversations import repository, service
from app.modules.conversations.usage import ModelCallUsage


class StorageTests(unittest.TestCase):
    """检查约束、注册与仓储事务边界。"""

    def test_model_contract(self):
        from app.modules.conversations.models.model_call import ModelCallRecord

        table = ModelCallRecord.__table__
        for name in ("input_tokens", "output_tokens", "total_tokens"):
            self.assertTrue(table.c[name].nullable)
        unique = [
            set(column.name for column in item.columns)
            for item in table.constraints
            if isinstance(item, UniqueConstraint)
        ]
        self.assertIn({"message_id", "run_id"}, unique)
        ddl = str(CreateTable(table).compile(dialect=postgresql.dialect()))
        self.assertIn("duration_ms >= 0", ddl)
        self.assertIn("ON DELETE RESTRICT", ddl)

    def test_registration(self):
        from app.db import model_registry
        from app.modules.conversations.models.model_call import ModelCallRecord

        self.assertIs(model_registry.ModelCallRecord, ModelCallRecord)

    def test_repository_scope_and_no_commit(self):
        session = MagicMock()
        message_id, workspace_id = uuid4(), uuid4()
        record = ModelCallUsage(run_id=uuid4(), provider="test", model="offline", status="completed", duration_ms=1)
        repository.add_model_usage(session, message_id=message_id, workspace_id=workspace_id, records=[record])
        rows = session.add_all.call_args.args[0]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].workspace_id, workspace_id)
        self.assertEqual(rows[0].message_id, message_id)
        self.assertIsNone(rows[0].total_tokens)
        session.commit.assert_not_called()
        session.begin.assert_not_called()

    def test_finish_signature(self):
        self.assertIn("model_usage", inspect.signature(service.finish_turn).parameters)


if __name__ == "__main__":
    if importlib.util.find_spec("app.modules.conversations.models.model_call") is None:
        raise SystemExit("待保存：model_call.py 及收尾保存代码尚未接入，未执行持久化验收。")
    unittest.main()
