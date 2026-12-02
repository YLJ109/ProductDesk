"""Agent 回归共用的离线模型，实际使用官方图和工具执行器。"""

import json

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk


class TestChatModel(FakeMessagesListChatModel):
    __test__ = False  # 模型替身不是 pytest 测试类。

    def bind_tools(self, tools, **kwargs):
        return self

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        response = self._generate(messages, stop=stop, run_manager=run_manager, **kwargs).generations[0].message
        if response.tool_calls:
            calls = [
                {"name": call["name"], "args": json.dumps(call["args"]), "id": call["id"], "index": index}
                for index, call in enumerate(response.tool_calls)
            ]
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=calls))
        else:
            for char in response.text:
                yield ChatGenerationChunk(message=AIMessageChunk(content=char))
