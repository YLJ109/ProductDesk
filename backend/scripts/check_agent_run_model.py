"""P7 第一步离线检查；不连接数据库，不调用模型，不执行迁移。"""

import importlib
import unittest
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable


class AgentRunTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from app.db import model_registry  # noqa: F401
        from app.db.base import Base

        cls.registered = "agent_runs" in Base.metadata.tables
        cls.model = importlib.import_module("app.modules.agent.models").AgentRun
        cls.schemas = importlib.import_module("app.modules.agent.schemas")
        cls.table = cls.model.__table__

    def test_registered_for_migrations(self):
        self.assertTrue(self.registered, "请在 app/db/model_registry.py 注册 AgentRun")

    def test_default_status_and_graph_version(self):
        self.assertEqual(str(self.table.c.status.server_default.arg), "pending")
        self.assertEqual(str(self.table.c.graph_version.server_default.arg), "1")
        self.assertNotIn("thread_id", self.table.c, "thread_id 由 run.id 派生，不重复存储")

    def test_request_is_unique_in_conversation(self):
        constraints = [item for item in self.table.constraints if isinstance(item, UniqueConstraint)]
        self.assertTrue(any(set(item.columns.keys()) == {"conversation_id", "request_id"} for item in constraints))

    def test_one_active_run_per_conversation(self):
        index = next(item for item in self.table.indexes if item.name == "uq_agent_runs_active_conversation")
        sql = str(CreateIndex(index).compile(dialect=postgresql.dialect()))
        self.assertTrue(index.unique)
        for status in ("pending", "running", "waiting"):
            self.assertIn(status, sql)
        self.assertNotIn("completed", sql)

    def test_foreign_keys_and_waiting_constraints_compile(self):
        sql = str(CreateTable(self.table).compile(dialect=postgresql.dialect()))
        for table in ("conversations", "workspaces", "knowledge_bases", "users", "ticket_drafts"):
            self.assertIn(f"REFERENCES {table}", sql)
        for name in (
            "ck_agent_runs_status",
            "ck_agent_runs_graph_version",
            "ck_agent_runs_draft_version",
            "ck_agent_runs_waiting_draft",
        ):
            self.assertIn(name, sql)

    def test_create_accepts_only_request_id(self):
        data = {"request_id": str(uuid4())}
        self.assertEqual(str(self.schemas.AgentRunCreate(**data).request_id), data["request_id"])
        for field in ("user_id", "workspace_id", "knowledge_base_id", "thread_id", "status"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                self.schemas.AgentRunCreate(**data, **{field: "forged"})

    def test_resume_limits_decision_and_version(self):
        for decision in ("confirm", "cancel"):
            self.assertEqual(self.schemas.AgentRunResume(decision=decision, draft_version=1).decision, decision)
        for data in (
            {"decision": "approve", "draft_version": 1},
            {"decision": "confirm", "draft_version": 0},
            {"decision": "confirm", "draft_version": 1, "subject": "替换草稿"},
        ):
            with self.subTest(data=data), self.assertRaises(ValidationError):
                self.schemas.AgentRunResume(**data)


def main():
    backend = Path(__file__).resolve().parents[1]
    if not (backend / "app/modules/agent/models.py").is_file():
        raise SystemExit("请先按 docs/architecture.md 保存模型、追加 Schema 并注册，再运行本脚本；当前未检查业务实现。")
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(AgentRunTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    print("通过：P7执行模型、输入约束和PostgreSQL DDL编译；未验证真实数据库迁移和并发约束")


if __name__ == "__main__":
    main()
