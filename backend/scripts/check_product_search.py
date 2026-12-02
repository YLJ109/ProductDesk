"""产品搜索工具与业务检查；模拟数据库，不调用模型。"""

import unittest
from unittest.mock import MagicMock, patch
from uuid import uuid4

from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.modules.agent import tools
from app.modules.products.repositories import product as repository
from app.modules.products.services import product as service
from app.modules.workspaces.exceptions import WorkspaceNotFoundError


class ProductSearchTests(unittest.TestCase):
    def setUp(self):
        self.workspace, self.user = uuid4(), uuid4()
        available = tools.create_product_tools(workspace_id=self.workspace, user_id=self.user)
        self.tool = next(item for item in available if item.name == "search_products")

    def test_input_schema_hides_identity(self):
        schema = self.tool.get_input_schema().model_json_schema()
        self.assertEqual(set(schema["properties"]), {"keyword", "limit"})
        self.assertFalse(schema["additionalProperties"])

    def test_tool_trims_keyword_and_uses_default_limit(self):
        with patch.object(tools, "SessionLocal") as factory:
            with patch.object(service, "search_products", return_value=[]) as search:
                result = self.tool.invoke({"keyword": "  AIR  "})
                search.assert_called_once_with(
                    factory.return_value.__enter__.return_value,
                    workspace_id=self.workspace,
                    user_id=self.user,
                    keyword="AIR",
                    limit=5,
                )
                self.assertEqual(result, [])

    def test_invalid_input_never_opens_session(self):
        values = [
            {},
            {"keyword": " "},
            {"keyword": "x" * 101},
            {"keyword": "AIR", "limit": 0},
            {"keyword": "AIR", "limit": 11},
            {"keyword": "AIR", "workspace_id": str(uuid4())},
        ]
        with patch.object(tools, "SessionLocal") as factory:
            for value in values:
                with self.subTest(value=value), self.assertRaises(ValidationError):
                    self.tool.invoke(value)
            factory.assert_not_called()

    def test_service_checks_permission_before_query(self):
        with patch.object(service.workspace_service, "require_workspace_member") as permission:
            with patch.object(repository, "search_products") as query:
                permission.side_effect = WorkspaceNotFoundError("无权访问")
                with self.assertRaises(WorkspaceNotFoundError):
                    service.search_products(MagicMock(), workspace_id=self.workspace, user_id=self.user, keyword="AIR")
                query.assert_not_called()

    def test_service_rejects_invalid_direct_calls(self):
        session = MagicMock()
        for keyword, limit in ((" ", 5), ("x" * 101, 5), ("AIR", 0), ("AIR", 11)):
            with self.subTest(keyword=keyword, limit=limit), self.assertRaises(ValueError):
                service.search_products(
                    session, workspace_id=self.workspace, user_id=self.user, keyword=keyword, limit=limit
                )
        session.begin.assert_not_called()

    def test_query_scope_limit_and_literal_wildcards(self):
        session = MagicMock()
        session.scalars.return_value.all.return_value = []
        repository.search_products(session, workspace_id=self.workspace, keyword="A%_", limit=3)
        statement = session.scalars.call_args.args[0]
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        self.assertIn("products.workspace_id =", sql)
        self.assertIn(self.workspace, compiled.params.values())
        self.assertIn(" OR ", sql)
        self.assertIn("LIMIT", sql)
        self.assertIn(3, compiled.params.values())
        self.assertIn("A/%/_", compiled.params.values())
        self.assertNotIn("products.status =", sql)  # 归档产品也能被搜索。


if __name__ == "__main__":
    unittest.main(verbosity=2)
