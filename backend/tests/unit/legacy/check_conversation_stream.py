"""对话流编排模拟测试，不访问数据库、Milvus 或模型。"""

import importlib
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4


class StreamTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.module = importlib.import_module("app.modules.conversations.streaming")
        schemas = importlib.import_module("app.modules.conversations.schemas")
        from app.modules.platform.model_config import environment_runtime

        self.mock(self.module, "load_runtime_model", MagicMock(return_value=environment_runtime()))
        self.data = schemas.MessageCreate(request_id=uuid4(), content="如何上传？")
        self.scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), conversation_id=uuid4())
        self.session = MagicMock()
        self.mock(self.module, "SessionLocal", MagicMock(return_value=self.session))
        self.session.__enter__.return_value = self.session
        self.turn = MagicMock(created=True, mode="knowledge", product_id=None)
        self.turn.model_dump.return_value = {"created": True}
        self.start = self.mock(self.module.conversation_service, "start_turn", MagicMock(return_value=self.turn))
        self.mock(self.module.conversation_service, "prepare_history", MagicMock(return_value=[]))
        self.finish = self.mock(self.module.conversation_service, "finish_turn", MagicMock(return_value=True))
        self.sources = self.mock(self.module.retrieval_service, "prepare_answer_sources", MagicMock(return_value=[]))
        self.check = self.mock(self.module.retrieval_service, "check_answer_sources", MagicMock())
        self.mock(self.module, "stream_answer", self.answer)
        self.rewrite = self.mock(self.module, "rewrite_question", AsyncMock(return_value=self.data.content))

    def mock(self, target, name, value):
        replacement = patch.object(target, name, value)
        replacement.start()
        self.addCleanup(replacement.stop)
        return value

    async def answer(self, question, context, *, history=None, callbacks=None):
        yield "第一段"
        yield "第二段"

    def stream(self):
        return self.module.stream_turn(self.data, **self.scope)

    async def test_saved_product_scope_reaches_retrieval(self):
        self.turn.product_id = uuid4()
        async for _ in self.stream():
            pass
        self.assertEqual(self.sources.call_args.kwargs["product_id"], self.turn.product_id)

    async def test_saved_product_scope_reaches_agent(self):
        self.turn.mode = "agent"
        self.turn.product_id = uuid4()
        received = {}

        async def events(question, **kwargs):
            received.update(kwargs)
            yield "delta", {"text": "已按产品范围查询"}

        self.mock(self.module, "stream_agent", events)
        async for _ in self.stream():
            pass
        self.assertEqual(received["product_id"], self.turn.product_id)

    async def test_agent_delta_arrives_before_generator_finishes(self):
        self.turn.mode = "agent"
        completed = False

        async def agent(question, **kwargs):
            nonlocal completed
            yield "delta", {"text": "第一段"}
            completed = True
            yield "delta", {"text": "第二段"}

        self.mock(self.module, "stream_agent", agent)
        events = self.stream()
        async for event in events:
            if "event: delta" in event:
                self.assertFalse(completed)
                self.check.assert_called()
                break
        remaining = [event async for event in events]
        self.assertIn("第二段", "".join(remaining))
        self.assertEqual(self.finish.call_args.kwargs["content"], "第一段第二段")

    async def test_failed_tool_cannot_complete_turn(self):
        self.turn.mode = "agent"

        async def agent(question, **kwargs):
            recorder = kwargs["execution_callback"]
            recorder.start("test", "tool")
            recorder.end("test", "failed")
            yield "delta", {"text": "正在处理"}

        self.mock(self.module, "stream_agent", agent)
        events = [event async for event in self.stream()]
        self.assertIn("event: error", events[-1])
        self.assertNotIn("event: done", "".join(events))
        self.assertEqual(self.finish.call_args.kwargs["status"], "failed")
        self.assertEqual(self.finish.call_args.kwargs["content"], "")

    async def test_agent_limit_preserves_safe_reason(self):
        self.turn.mode = "agent"

        async def limited(question, **kwargs):
            raise self.module.AgentLimitError("模型或工具调用已达上限，请缩小问题范围")
            yield

        self.mock(self.module, "stream_agent", limited)
        events = [event async for event in self.stream()]
        self.assertTrue(any("模型或工具调用已达上限" in event for event in events))
        self.assertFalse(any("资料已变化" in event for event in events))
        self.assertEqual(self.finish.call_args.kwargs["status"], "failed")

    async def test_complete_saves_before_done(self):
        events = []
        async for event in self.stream():
            if "event: done" in event:
                self.finish.assert_called_once()
            events.append(event)
        self.assertIn("event: done", events[-1])
        self.assertEqual(self.finish.call_args.kwargs["content"], "第一段第二段")
        self.assertEqual(self.finish.call_args.kwargs["status"], "completed")
        self.check.assert_called_once()

    async def test_close_after_validation_keeps_verified_reply(self):
        stream = self.stream()
        async for event in stream:
            if "event: delta" in event:
                break
        await stream.aclose()
        self.assertEqual(self.finish.call_args.kwargs["status"], "stopped")
        self.assertEqual(self.finish.call_args.kwargs["content"], "第一段第二段")

    async def test_failure_discards_unvalidated_reply(self):
        async def broken(question, context, *, history=None, callbacks=None):
            yield "已有正文"
            raise RuntimeError("模拟供应商错误")

        self.mock(self.module, "stream_answer", broken)
        with self.assertLogs(self.module.logger, level="ERROR") as logs:
            events = [event async for event in self.stream()]
        self.assertIn("模拟供应商错误", logs.output[0])
        self.assertIn("event: error", events[-1])
        self.assertNotIn("模拟供应商错误", "".join(events))
        self.assertEqual(self.finish.call_args.kwargs["status"], "failed")
        self.assertEqual(self.finish.call_args.kwargs["content"], "")
        self.assertFalse(any("event: delta" in event for event in events))

    async def test_duplicate_does_not_generate_or_finish(self):
        self.turn.created = False
        events = [event async for event in self.stream()]
        self.sources.assert_not_called()
        self.finish.assert_not_called()
        self.assertTrue(any("event: existing" in event for event in events))

    async def test_mode_mismatch_creates_no_messages(self):
        self.turn.mode = "unsupported"
        with self.assertLogs(self.module.logger, level="ERROR") as logs:
            events = [event async for event in self.stream()]
        self.assertIn("不支持的对话模式", logs.output[0])
        self.assertIn("event: error", events[-1])

    async def test_agent_uses_history_and_saves_draft_reference(self):
        self.turn.mode = "agent"
        draft_id = uuid4()

        async def agent(question, **kwargs):
            self.assertIn("history", kwargs)
            yield "delta", {"text": "助手回答"}
            yield "draft", {"id": str(draft_id)}

        self.mock(self.module, "stream_agent", agent)
        events = [event async for event in self.stream()]
        self.sources.assert_not_called()
        self.assertEqual(self.finish.call_args.kwargs["ticket_draft_id"], draft_id)
        self.assertEqual(self.finish.call_args.kwargs["content"], "助手回答")
        self.assertIn("event: done", events[-1])
        self.rewrite.assert_not_called()

    async def test_approval_is_prepared_after_message_is_saved(self):
        self.turn.mode = "agent"

        async def agent(question, **kwargs):
            yield "delta", {"text": "草稿已整理"}
            yield "draft", {"id": str(uuid4())}

        async def prepare(*args, **kwargs):
            self.finish.assert_called_once()
            self.assertEqual(self.finish.call_args.kwargs["status"], "completed")
            self.assertEqual(kwargs, dict(request_id=self.data.request_id, **self.scope))
            return SimpleNamespace(model_dump=lambda **_: {"id": "test-run", "status": "waiting"})

        self.mock(self.module, "stream_agent", agent)
        self.mock(self.module, "prepare_message_approval", prepare)
        events = [event async for event in self.module.stream_turn(self.data, **self.scope, checkpointer=object())]
        self.assertIn("event: approval", events[-2])
        self.assertIn("event: done", events[-1])

    async def test_approval_failure_keeps_completed_message(self):
        self.turn.mode = "agent"

        async def agent(question, **kwargs):
            yield "delta", {"text": "草稿已整理"}
            yield "draft", {"id": str(uuid4())}

        self.mock(self.module, "stream_agent", agent)
        self.mock(self.module, "prepare_message_approval", AsyncMock(side_effect=RuntimeError("模拟检查点不可用")))
        with self.assertLogs(self.module.logger, level="ERROR"):
            events = [event async for event in self.module.stream_turn(self.data, **self.scope, checkpointer=object())]
        self.assertEqual(self.finish.call_args.kwargs["status"], "completed")
        self.assertIn("event: approval_error", events[-2])
        self.assertIn("event: done", events[-1])

    async def test_agent_sources_are_rechecked_and_saved(self):
        self.turn.mode = "agent"
        from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseAnswerSource

        source = KnowledgeBaseAnswerSource(id=uuid4(), version_id=uuid4(), number=1, title="说明", content="有效正文")

        async def agent(question, **kwargs):
            yield "sources", [source.model_dump(mode="json")]
            yield "delta", {"text": "参考[1]"}

        self.mock(self.module, "stream_agent", agent)
        events = [event async for event in self.stream()]
        self.assertEqual(self.check.call_args.kwargs["sources"], [source])
        self.assertEqual(self.finish.call_args.kwargs["sources"], [source])
        self.assertIn("event: done", events[-1])

    async def test_rewritten_query_is_used_for_retrieval(self):
        self.rewrite.return_value = "AIR-01完整安装步骤"
        events = [event async for event in self.stream()]
        self.assertEqual(self.sources.call_args.kwargs["query"], "AIR-01完整安装步骤")
        self.assertIn("event: done", events[-1])

    async def test_revoked_access_discards_answer(self):
        self.check.side_effect = RuntimeError("资料权限已变化")
        with self.assertLogs(self.module.logger, level="ERROR") as logs:
            events = [event async for event in self.stream()]
        self.assertIn("资料权限已变化", logs.output[0])
        self.assertFalse(any("event: delta" in event or "event: sources" in event for event in events))
        self.assertEqual(self.finish.call_args.kwargs["content"], "")
        self.assertEqual(self.finish.call_args.kwargs["status"], "failed")
        self.assertIn("event: error", events[-1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
