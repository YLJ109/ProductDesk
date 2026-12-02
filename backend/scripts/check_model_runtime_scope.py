"""真实 HTTP 下验证不同事件循环的连接释放和轮次快照。"""

import asyncio
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from pydantic import SecretStr

from app.modules.platform.model_config import RuntimeModel, current_model
from app.modules.platform.schemas import ModelConnection
from app.modules.rag import answer


class Handler(BaseHTTPRequestHandler):
    """固定本机响应，不发送业务资料或访问供应商。"""

    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        body = json.dumps(
            {
                "id": "test",
                "object": "chat.completion",
                "created": 1,
                "model": data["model"],
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": data["model"]}, "finish_reason": "stop"}
                ],
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class RuntimeScopeTests(unittest.TestCase):
    """连续 asyncio.run 不共享已关闭循环中的连接池。"""

    def test_environment_client_ignores_proxy_and_closes(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        settings = answer.settings.model_copy(
            update={
                "llm_api_base": f"http://127.0.0.1:{server.server_port}/v1",
                "llm_api_key": SecretStr("fixture"),
                "llm_model": "environment-test",
            }
        )
        clients = []

        async def invoke():
            async with answer.model_runtime_scope():
                model = answer.create_bailian_chat()
                clients.append(model)
                self.assertEqual((await model.ainvoke("test")).content, "environment-test")

        try:
            with (
                patch.object(answer, "settings", settings),
                patch.dict(
                    os.environ,
                    {
                        "HTTP_PROXY": "http://127.0.0.1:1",
                        "HTTPS_PROXY": "http://127.0.0.1:1",
                        "NO_PROXY": "",
                        "ALL_PROXY": "http://127.0.0.1:1",
                        "no_proxy": "",
                    },
                ),
            ):
                asyncio.run(invoke())
            self.assertTrue(all(model.http_client.is_closed and model.http_async_client.is_closed for model in clients))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_separate_loops_and_pinned_turn(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        state = ["first"]
        clients = []

        def load():
            return current_model.get() or RuntimeModel(
                "ollama",
                ModelConnection(base_url=f"http://127.0.0.1:{server.server_port}/v1", model=state[0]),
                SecretStr("fixture"),
                1,
                "database",
            )

        async def invoke(expected):
            async with answer.model_runtime_scope():
                model = answer.create_chat_model()
                clients.append(model)
                self.assertEqual((await model.ainvoke("test")).content, expected)
                state[0] = "second"
                second = answer.create_chat_model()
                clients.append(second)
                self.assertEqual((await second.ainvoke("test")).content, expected)
            self.assertIsNone(current_model.get())

        try:
            with patch.object(answer, "load_runtime_model", side_effect=load):
                asyncio.run(invoke("first"))
                asyncio.run(invoke("second"))
            self.assertTrue(all(model.http_client.is_closed and model.http_async_client.is_closed for model in clients))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
