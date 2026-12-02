"""保存草稿的模拟测试；不连接数据库或模型。"""

import importlib
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4


class DraftStorageTests(unittest.TestCase):
    def setUp(self):
        self.service = importlib.import_module("app.modules.tickets.services.draft")
        schemas = importlib.import_module("app.modules.tickets.schemas")
        self.ids = dict(workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4())
        self.parent_id = uuid4()
        self.data = schemas.TicketDraftCreate(
            product_id=uuid4(),
            subject=" 故障 ",
            description=" 无法开机 ",
            evidence_ids=[self.parent_id, self.parent_id],
        )
        self.session = MagicMock()
        self.permission = self.mock(self.service, "require_readable_knowledge_base")
        self.product = self.mock(self.service.product_repository, "get_product_by_id")
        self.product.return_value = SimpleNamespace(id=self.data.product_id, name="测试产品", sku="DEMO-01")
        self.parents = self.mock(self.service.document_repository, "get_parent_chunks")
        self.parents.return_value = [SimpleNamespace(id=self.parent_id)]
        self.session.flush.side_effect = self.assign_defaults

    def mock(self, target, name):
        replacement = patch.object(target, name)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def assign_defaults(self):
        record = self.session.add.call_args.args[0]
        record.id = uuid4()
        record.version = 1

    def save(self):
        return self.service.save_ticket_draft(self.session, self.data, **self.ids)

    def test_saved_content_and_receipt(self):
        before = datetime.now(UTC)
        result = self.save()
        record = self.session.add.call_args.args[0]
        self.assertEqual(record.workspace_id, self.ids["workspace_id"])
        self.assertEqual(record.created_by, self.ids["user_id"])
        self.assertEqual(record.subject, "故障")
        self.assertEqual(record.evidence_ids, [str(self.parent_id)])
        self.assertEqual(result.id, record.id)
        self.assertEqual(result.version, 1)
        self.assertGreater(result.expires_at, before)
        self.permission.assert_called_once_with(self.session, **self.ids)
        self.product.assert_called_once_with(self.session, self.data.product_id, workspace_id=self.ids["workspace_id"])
        self.session.begin.assert_called_once()

    def test_permission_denial_writes_nothing(self):
        from app.modules.workspaces.exceptions import WorkspacePermissionError

        self.permission.side_effect = WorkspacePermissionError("不可访问")
        with self.assertRaises(WorkspacePermissionError):
            self.save()
        self.session.add.assert_not_called()

    def test_missing_product_writes_nothing(self):
        from app.modules.products.exceptions import ProductNotFoundError

        self.product.return_value = None
        with self.assertRaises(ProductNotFoundError):
            self.save()
        self.session.add.assert_not_called()

    def test_missing_evidence_writes_nothing(self):
        from app.modules.knowledge.exceptions import DocumentNotFoundError

        self.parents.return_value = []
        with self.assertRaises(DocumentNotFoundError):
            self.save()
        self.session.add.assert_not_called()

    def test_failed_write_exits_transaction_with_error(self):
        self.session.flush.side_effect = RuntimeError("模拟写入失败")
        with self.assertRaises(RuntimeError):
            self.save()
        # 模拟测试只能证明异常交给事务上下文；真实回滚需数据库集成测试。
        exit_args = self.session.begin.return_value.__exit__.call_args.args
        self.assertIs(exit_args[0], RuntimeError)


if __name__ == "__main__":
    unittest.main(verbosity=2)
