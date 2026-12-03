"""对话 HTTP 接口模拟测试；保留真实登录/CSRF依赖，模拟外部存储。"""

import importlib
import unittest
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.common.web import dependencies
from app.common.web.exception_handlers import register_exception_handlers
from app.core.config import get_settings
from app.db.session import get_db
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.conversations.exceptions import ConversationNotFoundError
from app.modules.conversations.schemas import ConversationPage, ConversationRead, MessagePage


class ConversationApiTests(unittest.TestCase):
    def setUp(self):
        api = importlib.import_module("app.modules.conversations.router")
        self.ids = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4())
        self.session = MagicMock()
        app = FastAPI()
        app.include_router(api.router, prefix="/api/v1")
        register_exception_handlers(app)
        app.dependency_overrides[get_db] = lambda: self.session
        self.capacity = MagicMock()
        self.capacity.eval.return_value = 0
        app.dependency_overrides[dependencies.get_redis] = lambda: self.capacity
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.client.cookies.set(get_settings().session_cookie_name, "test-session")
        self.headers = {"X-CSRF-Token": "x" * 43}
        self.url = f"/api/v1/workspaces/{self.ids['workspace_id']}/knowledge-bases/{self.ids['knowledge_base_id']}/conversations"
        user = CurrentUserResponse(id=self.ids["user_id"], email="reader@example.com")
        self.login = self.mock(dependencies.session_service, "get_current_user", user)
        self.mock(dependencies.session_service, "get_session_csrf", "x" * 43)
        now = datetime.now(UTC)
        self.record = ConversationRead(
            id=uuid4(),
            workspace_id=self.ids["workspace_id"],
            knowledge_base_id=self.ids["knowledge_base_id"],
            mode="agent",
            title="新对话",
            created_at=now,
            updated_at=now,
        )
        self.create = self.mock(api.conversation_service, "create_conversation", self.record)
        self.listing = self.mock(
            api.conversation_service,
            "list_conversations",
            ConversationPage(items=[self.record], total=1, page=1, page_size=20),
        )
        self.messages = self.mock(api.conversation_service, "list_messages", MessagePage(items=[], has_more=False))

    def test_capacity_failure_is_http_error_before_stream(self):
        from redis.exceptions import RedisError

        api = importlib.import_module("app.modules.conversations.router")
        for result, status in [(1, 429), (2, 429), (3, 429)]:
            self.capacity.eval.return_value = result
            with patch.object(api, "stream_turn") as stream:
                response = self.client.post(
                    f"{self.url}/{self.record.id}/messages/stream",
                    json={"request_id": str(uuid4()), "content": "你好"},
                    headers=self.headers,
                )
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.headers["Retry-After"], "60")
                stream.assert_not_called()
        self.capacity.eval.side_effect = RedisError("fixture")
        response = self.client.post(
            f"{self.url}/{self.record.id}/messages/stream",
            json={"request_id": str(uuid4()), "content": "你好"},
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 503)

    def mock(self, target, name, value):
        replacement = patch.object(target, name, return_value=value)
        result = replacement.start()
        self.addCleanup(replacement.stop)
        return result

    def test_create_scope_and_cache(self):
        response = self.client.post(self.url, json={"mode": "agent"}, headers=self.headers)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.create.call_args.kwargs, self.ids)
        self.assertEqual(response.json()["id"], str(self.record.id))

    def test_get_does_not_require_csrf(self):
        response = self.client.get(self.url, params={"mode": "agent"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.listing.assert_called_once_with(self.session, **self.ids, mode="agent", page=1, page_size=20)
        response = self.client.get(f"{self.url}/{self.record.id}/messages", params={"after_position": 5, "limit": 10})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.messages.assert_called_once_with(
            self.session, **self.ids, conversation_id=self.record.id, after_position=5, limit=10
        )

    def test_post_requires_csrf(self):
        self.assertEqual(self.client.post(self.url, json={"mode": "agent"}).status_code, 403)
        self.create.assert_not_called()

    def test_login_required(self):
        self.login.side_effect = LoginRequiredError("未登录")
        self.assertEqual(self.client.get(self.url, params={"mode": "agent"}).status_code, 401)
        self.listing.assert_not_called()

    def test_input_limits(self):
        for params in ({"mode": "bad"}, {"mode": "agent", "page": 0}, {"mode": "agent", "page_size": 101}):
            self.assertEqual(self.client.get(self.url, params=params).status_code, 422)
        for params in ({"after_position": -1}, {"limit": 101}):
            self.assertEqual(self.client.get(f"{self.url}/{self.record.id}/messages", params=params).status_code, 422)
        self.listing.assert_not_called()
        self.messages.assert_not_called()

    def test_missing_conversation_has_safe_response(self):
        self.messages.side_effect = ConversationNotFoundError("内部细节不应返回")
        response = self.client.get(f"{self.url}/{self.record.id}/messages")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "对话不存在或不可访问"})
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_registered_in_main_router(self):
        from app.api.router import api_router

        app = FastAPI()
        app.include_router(api_router)
        paths = app.openapi()["paths"]
        base = "/api/v1/workspaces/{workspace_id}/knowledge-bases/{knowledge_base_id}/conversations"
        self.assertIn("post", paths[base])
        self.assertIn("get", paths[base])
        self.assertIn("get", paths[base + "/{conversation_id}/messages"])

    def test_stream_passes_application_checkpointer(self):
        api = importlib.import_module("app.modules.conversations.router")
        checkpointer = object()
        self.client.app.state.checkpointer = checkpointer
        received = {}

        async def events(data, **scope):
            received.update(scope)
            yield "event: done\ndata: {}\n\n"

        with patch.object(api, "stream_turn", events):
            response = self.client.post(
                f"{self.url}/{self.record.id}/messages/stream",
                json={"request_id": str(uuid4()), "content": "你好"},
                headers=self.headers,
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIs(received["checkpointer"], checkpointer)
        self.assertEqual(received["user_id"], self.ids["user_id"])
        self.assertIn("event: done", response.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
