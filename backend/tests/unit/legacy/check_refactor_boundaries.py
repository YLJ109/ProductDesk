"""认证错误语义和并行来源边界检查，不连接外部服务。"""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

from langchain_core.messages import ToolMessage
from starlette.requests import Request

from app.common.web.exception_handlers import authentication_error
from app.integrations.exceptions import MailDeliveryError
from app.modules.agent.service import _tool_events
from app.modules.auth.exceptions import AccountUnavailableError
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseSearchHit
from app.modules.knowledge.services.retrieval import SourceCollector


class BoundaryTests(unittest.TestCase):
    def request(self, path):
        return Request(
            {
                "type": "http",
                "method": "POST",
                "path": path,
                "headers": [],
                "route": SimpleNamespace(name="任意重命名的函数"),
            }
        )

    def test_password_error_contract_survives_endpoint_rename(self):
        response = authentication_error(
            self.request("/api/v1/auth/login/password"), AccountUnavailableError("内部信息")
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(json.loads(response.body)["detail"], "邮箱或密码错误")

    def test_invitation_delivery_error_keeps_committed_fact(self):
        response = authentication_error(
            self.request(f"/api/v1/workspaces/{uuid4()}/members"), MailDeliveryError("smtp")
        )
        self.assertEqual(response.status_code, 503)
        self.assertIn("邀请已保存", json.loads(response.body)["detail"])
        self.assertNotIn("smtp", response.body.decode())

    def test_concurrent_duplicate_sources_have_one_number_and_shared_budget(self):
        collector = SourceCollector(8)
        hit = KnowledgeBaseSearchHit(id=uuid4(), version_id=uuid4(), title="来源", content="123456")
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: collector.collect([hit]), range(12)))
        self.assertEqual(len(collector.snapshot()), 1)
        self.assertTrue(all(result[0].number == 1 for result in results))
        second = hit.model_copy(update={"id": uuid4(), "content": "abcdef"})
        self.assertEqual(collector.collect([second])[0].content, "ab")

    def test_parallel_tool_snapshots_never_shrink_sources(self):
        messages = [
            ToolMessage(content="", tool_call_id="a", artifact={"sources": [{"number": 1}, {"number": 2}]}),
            ToolMessage(content="", tool_call_id="b", artifact={"sources": [{"number": 1}]}),
        ]
        events = _tool_events(messages)
        self.assertEqual(events, [("sources", [{"number": 1}, {"number": 2}])])


if __name__ == "__main__":
    unittest.main(verbosity=2)
