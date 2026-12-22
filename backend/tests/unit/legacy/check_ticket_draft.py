"""验证草稿工具调用保存 Service；不连接真实数据库。"""

import unittest
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

from pydantic import ValidationError

from app.modules.agent import tools
from app.modules.agent.schemas import PrepareTicketInput
from app.modules.tickets.schemas import TicketDraftCreate, TicketDraftSaved
from app.modules.workspaces.exceptions import WorkspacePermissionError


class TicketDraftTests(unittest.TestCase):
    def setUp(self):
        self.ids = dict(workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4())
        self.product_id, self.parent_id, self.draft_id = uuid4(), uuid4(), uuid4()
        self.session = MagicMock()
        factory = patch.object(tools, "SessionLocal")
        factory.start().return_value.__enter__.return_value = self.session
        self.addCleanup(factory.stop)
        saving = patch.object(tools, "save_ticket_draft")
        self.save = saving.start()
        self.addCleanup(saving.stop)
        self.save.return_value = TicketDraftSaved(
            id=self.draft_id, version=1, expires_at=datetime.now(UTC), product_name="测试产品", product_sku="DEMO-01"
        )
        self.tool = tools.create_ticket_tools(**self.ids)[0]
        self.data = dict(product_id=str(self.product_id), subject=" 故障 ", description=" 无法开机 ")

    def invoke_draft(self, args):
        message = self.tool.invoke({"type": "tool_call", "name": self.tool.name, "id": "draft-test", "args": args})
        return message.artifact["draft"]

    def test_repeated_calls_save_once(self):
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(self.invoke_draft, [self.data] * 3))
        self.assertEqual({result["id"] for result in results}, {str(self.draft_id)})
        self.save.assert_called_once()

    def test_different_second_draft_is_rejected(self):
        from app.modules.agent.exceptions import AgentError

        self.invoke_draft(self.data)
        with self.assertRaises(AgentError):
            self.invoke_draft({**self.data, "subject": "另一个问题"})
        self.save.assert_called_once()

    def test_input_model_is_shared(self):
        self.assertIs(PrepareTicketInput, TicketDraftCreate)

    def test_saved_receipt_and_scope(self):
        result = self.invoke_draft({**self.data, "evidence_ids": [str(self.parent_id)] * 2})
        self.assertEqual(result["id"], str(self.draft_id))
        self.assertEqual(result["version"], 1)
        self.assertEqual(result["product_name"], "测试产品")
        self.assertEqual(result["subject"], "故障")
        self.assertEqual(result["evidence_ids"], [str(self.parent_id)])
        self.save.assert_called_once()
        self.assertIs(self.save.call_args.args[0], self.session)
        self.assertEqual(self.save.call_args.kwargs, self.ids)
        self.session.begin.assert_not_called()  # 事务由 Service 管理。

    def test_ticket_uses_only_this_turns_source_numbers(self):
        from app.modules.agent.exceptions import AgentError

        collector = MagicMock()
        collector.snapshot.return_value = [{"number": 1, "id": str(self.parent_id)}]
        self.tool = tools.create_ticket_tools(**self.ids, sources=collector)[0]
        with self.assertRaises(AgentError):
            self.invoke_draft({**self.data, "source_numbers": [2]})
        self.save.assert_not_called()
        result = self.invoke_draft({**self.data, "source_numbers": [1]})
        self.assertEqual(result["evidence_ids"], [str(self.parent_id)])

    def test_empty_evidence(self):
        self.assertEqual(self.invoke_draft(self.data)["evidence_ids"], [])

    def test_permission_error_propagates(self):
        self.save.side_effect = WorkspacePermissionError("不可访问")
        with self.assertRaises(WorkspacePermissionError):
            self.invoke_draft(self.data)

    def test_invalid_input_never_saves(self):
        for extra in ({"subject": " "}, {"user_id": str(uuid4())}, {"evidence_ids": [str(uuid4())] * 11}):
            with self.subTest(extra=extra), self.assertRaises(ValidationError):
                self.invoke_draft({**self.data, **extra})
        self.save.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
