"""模型配置的安全边界与工厂快照离线检查。"""

import json
import unittest
from unittest.mock import patch

import httpx
from pydantic import SecretStr

from app.modules.platform import model_config
from app.modules.platform.schemas import ModelConfigurationWrite, ModelConnection
from app.modules.rag import answer


class ModelConfigurationTests(unittest.TestCase):
    """不访问数据库或外部服务，验证 URL 和模型客户端参数。"""

    def test_endpoint_restrictions(self):
        for url in (
            "file:///etc/passwd",
            "https://name:password@localhost/v1",
            "https://localhost/v1?key=secret",
            "http://169.254.169.254/v1",
            "https://unapproved.invalid/v1",
            "https://localhost:99999/v1",
        ):
            with self.assertRaises(ValueError):
                model_config.validate_connection(ModelConnection(base_url=url, model="test"), "bailian", active=True)
        model_config.validate_connection(
            ModelConnection(base_url="http://127.0.0.1:11434/v1", model="test"), "ollama", active=True
        )

    def test_secret_not_in_runtime_repr(self):
        runtime = model_config.RuntimeModel(
            "ollama", ModelConnection(model="test"), SecretStr("private-key"), 1, "database"
        )
        self.assertNotIn("private-key", repr(runtime))

    def test_factory_uses_pinned_snapshot(self):
        runtime = model_config.RuntimeModel(
            "ollama",
            ModelConnection(base_url="http://127.0.0.1:11434/v1", model="chosen-local", stream_usage=False),
            SecretStr("test"),
            7,
            "database",
        )
        token = model_config.current_model.set(runtime)
        try:
            with (
                patch.object(answer, "ChatOpenAI") as factory,
                patch.object(answer.httpx, "Client"),
                patch.object(answer.httpx, "AsyncClient"),
            ):
                answer.create_chat_model()
                self.assertEqual(factory.call_args.kwargs["model"], "chosen-local")
                self.assertFalse(factory.call_args.kwargs["stream_usage"])
        finally:
            model_config.current_model.reset(token)
        self.assertIsNone(model_config.current_model.get())

    def test_input_rejects_privilege_fields(self):
        with self.assertRaises(ValueError):
            ModelConfigurationWrite.model_validate(
                {
                    "expected_version": 0,
                    "active_provider": "bailian",
                    "cloud": {},
                    "local": {},
                    "reason": "test",
                    "is_platform_admin": True,
                }
            )


class ConnectionProbeTests(unittest.IsolatedAsyncioTestCase):
    """HTTP 模拟失败路径，检查实际 SDK 发送参数和重定向行为。"""

    async def test_fixed_budget_redaction_redirect_and_timeout(self):
        real_client = httpx.AsyncClient
        runtime = model_config.RuntimeModel(
            "bailian",
            ModelConnection(base_url="https://localhost/v1", model="fixture"),
            SecretStr("private-key"),
            1,
            "test",
        )
        for mode in ("redirect", "error", "timeout"):
            requests = []

            async def handler(request):
                requests.append(request)
                data = json.loads(request.content)
                self.assertEqual(data["max_tokens"], 8)
                self.assertEqual(data["messages"], [{"role": "user", "content": "只回复：好"}])
                if mode == "timeout":
                    raise httpx.ReadTimeout("private-key provider detail")
                if mode == "redirect":
                    return httpx.Response(302, headers={"Location": "https://unapproved.invalid/key"})
                return httpx.Response(401, json={"error": {"message": "private-key provider detail"}})

            case = self

            class MockClient(real_client):
                def __init__(self, **kwargs):
                    case.assertFalse(kwargs["follow_redirects"])
                    case.assertFalse(kwargs["trust_env"])
                    case.assertEqual(kwargs["timeout"], 8)
                    super().__init__(transport=httpx.MockTransport(handler), **kwargs)

            with patch.object(model_config.httpx, "AsyncClient", MockClient):
                result = await model_config.test_connection(runtime)
            self.assertFalse(result["ok"])
            self.assertNotIn("private-key", str(result))
            self.assertNotIn("provider detail", str(result))
            self.assertEqual(len(requests), 1)


if __name__ == "__main__":
    unittest.main()
