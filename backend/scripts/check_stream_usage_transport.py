"""离线检查 SDK 发出的流式参数和尾包用量解析，不访问网络。"""

import json
import unittest

import httpx
from langchain_openai import ChatOpenAI

from app.modules.conversations.usage import ModelUsageRecorder


class StreamUsageTests(unittest.IsolatedAsyncioTestCase):
    """HTTP 为模拟传输，SDK、异步流与回调为实际库。"""

    async def run_stream(self, *, enabled=True, reported=True):
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            frames = [
                {
                    "id": "offline",
                    "object": "chat.completion.chunk",
                    "model": "offline",
                    "choices": [{"index": 0, "delta": {"role": "assistant", "content": "好"}, "finish_reason": None}],
                },
                {
                    "id": "offline",
                    "object": "chat.completion.chunk",
                    "model": "offline",
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                },
            ]
            if reported:
                frames.append(
                    {
                        "id": "offline",
                        "object": "chat.completion.chunk",
                        "model": "offline",
                        "choices": [],
                        "usage": {"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5},
                    }
                )
            body = "".join("data: " + json.dumps(frame) + "\n\n" for frame in frames) + "data: [DONE]\n\n"
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=body)

        recorder = ModelUsageRecorder("test", "offline")
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            model = ChatOpenAI(
                api_key="offline-key",
                base_url="https://offline.invalid/v1",
                model="offline",
                http_async_client=client,
                stream_usage=enabled,
                max_retries=0,
            )
            chunks = [chunk async for chunk in model.astream("测试", config={"callbacks": [recorder]})]
        return requests, chunks, recorder.finish()

    async def test_enabled_usage_tail(self):
        requests, chunks, records = await self.run_stream()
        self.assertEqual(requests[0]["stream_options"], {"include_usage": True})
        self.assertTrue(chunks)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].total_tokens, 5)

    async def test_missing_usage_remains_unknown(self):
        _, _, records = await self.run_stream(reported=False)
        self.assertIsNone(records[0].total_tokens)
        self.assertEqual(records[0].status, "completed")

    async def test_disabled_sends_no_option(self):
        requests, _, _ = await self.run_stream(enabled=False, reported=False)
        self.assertNotIn("stream_options", requests[0])


if __name__ == "__main__":
    unittest.main()
