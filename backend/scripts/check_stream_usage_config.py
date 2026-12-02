"""客户端工厂用量配置检查，不发出网络请求。"""

import inspect
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pydantic import SecretStr

from app.modules.rag import answer


class ConfigurationTests(unittest.TestCase):
    """验证两个工厂各使用自己的开关，不硬编码开启。"""

    def test_factory_switches(self):
        settings = SimpleNamespace(
            llm_api_base="https://offline.invalid/v1",
            llm_api_key=SecretStr("offline"),
            llm_model="offline",
            llm_timeout_seconds=5,
            llm_max_tokens=8,
            ollama_model="offline-local",
            ollama_api_base="http://localhost:11434/v1",
            ollama_api_key=SecretStr("offline"),
            ollama_timeout_seconds=5,
            llm_stream_usage=True,
            ollama_stream_usage=False,
        )
        with patch.object(answer, "settings", settings), patch.object(answer, "ChatOpenAI") as factory:
            answer.create_bailian_chat()
            self.assertIs(factory.call_args.kwargs["stream_usage"], True)
            answer.create_ollama_chat()
            self.assertIs(factory.call_args.kwargs["stream_usage"], False)
            settings.llm_stream_usage = False
            answer.create_bailian_chat()
            self.assertIs(factory.call_args.kwargs["stream_usage"], False)


if __name__ == "__main__":
    if "stream_usage=" not in inspect.getsource(answer.create_bailian_chat):
        raise SystemExit("待保存：两个模型工厂尚未接入 stream_usage 配置；探测成功不等于业务已启用。")
    unittest.main()
