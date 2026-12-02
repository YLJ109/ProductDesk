"""会话产品范围：服务端校验、工具拒绝越界与检索透传。"""

import argparse
import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.session import engine
from app.modules.agent import tools
from app.modules.agent.exceptions import AgentError
from app.modules.conversations import service
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.schemas import ConversationCreate
from app.modules.products.exceptions import ProductNotFoundError


class ScopeTests(unittest.TestCase):
    def test_product_must_belong_to_workspace(self):
        session = MagicMock()
        with (
            patch.object(service, "require_readable_knowledge_base"),
            patch.object(service.product_repository, "get_product_by_id", return_value=None),
        ):
            with self.assertRaises(ProductNotFoundError):
                service.create_conversation(
                    session,
                    ConversationCreate(mode="agent", product_id=uuid4()),
                    workspace_id=uuid4(),
                    knowledge_base_id=uuid4(),
                    user_id=uuid4(),
                )
        session.add.assert_not_called()

    def test_product_tool_rejects_other_model_before_database(self):
        with patch.object(tools, "SessionLocal") as database:
            query = tools.create_product_tools(workspace_id=uuid4(), user_id=uuid4(), scoped_product_id=uuid4())[0]
            with self.assertRaises(AgentError):
                query.invoke({"product_id": str(uuid4())})
            database.assert_not_called()

    def test_draft_tool_rejects_other_model_before_write(self):
        with patch.object(tools, "SessionLocal") as database:
            action = tools.create_ticket_tools(
                workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4(), scoped_product_id=uuid4()
            )[0]
            with self.assertRaises(AgentError):
                action.invoke({"product_id": str(uuid4()), "subject": "设备故障", "description": "无法联网"})
            database.assert_not_called()

    def test_knowledge_tool_passes_fixed_product_scope(self):
        product_id = uuid4()
        with (
            patch.object(tools, "SessionLocal"),
            patch.object(tools.retrieval_service, "search_parent_chunks", return_value=[]) as search,
        ):
            query = tools.create_knowledge_tools(
                workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4(), scoped_product_id=product_id
            )[0]
            query.invoke({"query": "如何联网"})
            self.assertEqual(search.call_args.kwargs["product_id"], product_id)


def check_live():
    # 借用可访问业务范围作外键，新增对话只在外层测试事务内，结束回滚。
    with engine.connect() as connection:
        outer = connection.begin()
        try:
            row = (
                connection.execute(
                    text("""SELECT m.user_id, m.workspace_id, k.id AS base_id, p.id AS product_id
                FROM memberships m JOIN workspaces w ON w.id=m.workspace_id
                JOIN users u ON u.id=m.user_id JOIN knowledge_bases k ON k.workspace_id=w.id
                JOIN products p ON p.workspace_id=w.id
                WHERE m.status='active' AND m.role IN ('owner','admin') AND w.status='active'
                AND w.deleted_at IS NULL AND k.deleted_at IS NULL AND u.status='active' LIMIT 1""")
                )
                .mappings()
                .first()
            )
            if row is None:
                raise RuntimeError("没有可用的管理员、产品和知识库组合，真实检查未运行")
            scope = dict(workspace_id=row["workspace_id"], knowledge_base_id=row["base_id"], user_id=row["user_id"])
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                saved = service.create_conversation(
                    session,
                    ConversationCreate(mode="agent", product_id=row["product_id"], title="产品范围事务验收"),
                    **scope,
                )
            with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
                loaded = session.scalar(select(Conversation).where(Conversation.id == saved.id))
                assert loaded.product_id == row["product_id"]
            print("通过：真实 PostgreSQL 创建对话后新 Session 读取，产品范围正确；外层事务回滚")
        finally:
            outer.rollback()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args, rest = parser.parse_known_args()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ScopeTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.live:
        check_live()
