"""产品详情工具检查：模拟业务服务，不连接数据库或模型。"""

import unittest
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

from pydantic import ValidationError

from app.modules.agent import tools
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.products.schemas.product import ProductRead


class ProductToolTests(unittest.TestCase):
    def setUp(self):
        self.workspace, self.user, self.product_id = uuid4(), uuid4(), uuid4()
        self.factory_patch = patch.object(tools, "SessionLocal")
        self.factory = self.factory_patch.start()
        self.addCleanup(self.factory_patch.stop)
        self.session = MagicMock()
        self.factory.return_value.__enter__.return_value = self.session
        self.service_patch = patch.object(tools.product_service, "get_product_by_id")
        self.service = self.service_patch.start()
        self.addCleanup(self.service_patch.stop)
        now = datetime.now(UTC)
        self.service.return_value = ProductRead(
            id=self.product_id,
            sku="TEST-001",
            name="测试产品",
            description=None,
            status="active",
            version=1,
            created_at=now,
            updated_at=now,
        )
        available = tools.create_product_tools(workspace_id=self.workspace, user_id=self.user)
        self.tool = next(item for item in available if item.name == "get_product")

    def test_model_only_sees_product_id(self):
        schema = self.tool.get_input_schema().model_json_schema()
        self.assertEqual(set(schema["properties"]), {"product_id"})
        self.assertFalse(schema["additionalProperties"])
        self.assertTrue(self.tool.description)

    def test_call_passes_authenticated_context(self):
        result = self.tool.invoke({"product_id": str(self.product_id)})
        self.service.assert_called_once_with(
            self.session, self.product_id, workspace_id=self.workspace, user_id=self.user
        )
        self.assertEqual(result["id"], str(self.product_id))
        self.assertEqual(result["sku"], "TEST-001")
        self.assertIsInstance(result["created_at"], str)
        self.factory.return_value.__exit__.assert_called_once()

    def test_invalid_or_extra_parameters(self):
        for data in (
            {},
            {"product_id": "TEST-001"},
            {"product_id": str(self.product_id), "user_id": str(uuid4())},
            {"product_id": str(self.product_id), "workspace_id": str(uuid4())},
        ):
            with self.subTest(data=data), self.assertRaises(ValidationError):
                self.tool.invoke(data)
        self.factory.assert_not_called()
        self.service.assert_not_called()

    def test_business_error_is_not_success(self):
        self.service.side_effect = ProductNotFoundError("产品不存在")
        with self.assertRaises(ProductNotFoundError):
            self.tool.invoke({"product_id": str(self.product_id)})
        self.factory.return_value.__exit__.assert_called_once()

    def test_users_have_separate_tools(self):
        other_workspace, other_user = uuid4(), uuid4()
        available = tools.create_product_tools(workspace_id=other_workspace, user_id=other_user)
        other = next(item for item in available if item.name == "get_product")
        other.invoke({"product_id": str(self.product_id)})
        self.service.assert_called_with(self.session, self.product_id, workspace_id=other_workspace, user_id=other_user)
        self.tool.invoke({"product_id": str(self.product_id)})
        self.service.assert_called_with(self.session, self.product_id, workspace_id=self.workspace, user_id=self.user)


if __name__ == "__main__":
    unittest.main(verbosity=2)
