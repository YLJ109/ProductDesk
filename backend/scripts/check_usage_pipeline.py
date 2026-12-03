"""两种对话用量传递验收，模型/数据库为离线替身。"""

import inspect
import unittest
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from app.modules.agent import service as agent_service
from app.modules.conversations import streaming
from app.modules.conversations.execution import ExecutionRecorder
from app.modules.conversations.usage import ModelUsageRecorder
from tests.unit.legacy.check_agent_stream import AgentStreamTests
from tests.unit.legacy.check_conversation_stream import StreamTests


class UsagePipelineTests(unittest.IsolatedAsyncioTestCase):
    """复用已有对话夹具，检查收尾收到的实际回调记录。"""

    setUp = StreamTests.setUp
    mock = StreamTests.mock

    async def answer(self, *args, callbacks=None, **kwargs):
        run_id = uuid4()
        for callback in callbacks or []:
            callback.on_chat_model_start({}, [], run_id=run_id)
            callback.on_llm_end(
                LLMResult(
                    generations=[
                        [
                            ChatGeneration(
                                message=AIMessage(
                                    content="回答",
                                    usage_metadata={"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
                                )
                            )
                        ]
                    ]
                ),
                run_id=run_id,
            )
        yield "回答"

    async def test_knowledge_save(self):
        await self.collect()
        records = self.finish.call_args.kwargs["model_usage"]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].total_tokens, 5)
        self.assertIn("callbacks", self.rewrite.call_args.kwargs)

    async def collect(self):
        return [event async for event in streaming.stream_turn(self.data, **self.scope)]

    async def test_failed_call_is_saved(self):
        async def broken(*args, callbacks=None, **kwargs):
            run_id = uuid4()
            for callback in callbacks or []:
                callback.on_chat_model_start({}, [], run_id=run_id)
                callback.on_llm_error(RuntimeError("private"), run_id=run_id)
            raise RuntimeError("offline failure")
            yield

        with patch.object(streaming, "stream_answer", broken):
            await self.collect()
        records = self.finish.call_args.kwargs["model_usage"]
        self.assertEqual(records[0].status, "failed")
        self.assertIsNone(records[0].total_tokens)

    async def test_duplicate_request_does_not_save(self):
        self.turn.created = False
        await self.collect()
        self.finish.assert_not_called()


class AgentUsageTests(unittest.IsolatedAsyncioTestCase):
    """执行真实业务图，模型为项目既有离线模型。"""

    setUp = AgentStreamTests.setUp
    model = AgentStreamTests.model

    async def test_both_callbacks(self):
        self.model([AIMessage(content="离线回答")])
        usage = ModelUsageRecorder("test", "offline")
        execution = ExecutionRecorder()
        events = [
            event
            async for event in agent_service.stream_agent(
                "你好", **self.scope, execution_callback=execution, usage_callback=usage
            )
        ]
        self.assertTrue(events)
        self.assertTrue(usage.finish())
        self.assertTrue(execution.finish("completed").steps)
        self.assertTrue(all(row.status == "completed" for row in usage.finish()))


if __name__ == "__main__":
    if "usage_callback" not in inspect.signature(agent_service.stream_agent).parameters:
        raise SystemExit("待保存：agent/service.py 和 conversations/streaming.py 用量接线尚未完成。")
    suite = unittest.TestSuite()
    for case in (UsagePipelineTests, AgentUsageTests):
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(case))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
