"""模型用量回调检查，不调用供应商。"""

import importlib.util
import unittest
from uuid import uuid4

from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult


class UsageTests(unittest.TestCase):
    """验证供应商数据、未知用量、幂等与封存。"""

    def setUp(self):
        from app.modules.conversations.usage import ModelUsageRecorder

        self.recorder = ModelUsageRecorder("bailian", "test-model")
        self.run = uuid4()
        self.recorder.on_chat_model_start({}, [[AIMessage(content="private")]], run_id=self.run)

    def result(self, usage=None, output=None):
        message = AIMessage(content="private", usage_metadata=usage)
        return LLMResult(generations=[[ChatGeneration(message=message)]], llm_output=output)

    def test_reported_usage_once(self):
        response = self.result({"input_tokens": 2, "output_tokens": 3, "total_tokens": 5})
        self.recorder.on_llm_end(response, run_id=self.run)
        self.recorder.on_llm_end(response, run_id=self.run)
        rows = self.recorder.finish()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].input_tokens, 2)
        self.assertEqual(rows[0].total_tokens, 5)
        self.assertNotIn("private", rows[0].model_dump_json())

    def test_unknown_is_not_zero(self):
        self.recorder.on_llm_end(self.result(), run_id=self.run)
        row = self.recorder.finish()[0]
        self.assertIsNone(row.input_tokens)
        self.assertIsNone(row.total_tokens)
        self.assertEqual(row.status, "completed")

    def test_explicit_zero(self):
        self.recorder.on_llm_end(
            self.result({"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}), run_id=self.run
        )
        self.assertEqual(self.recorder.finish()[0].total_tokens, 0)

    def test_legacy_and_invalid(self):
        self.recorder.on_llm_end(
            self.result(output={"token_usage": {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}}),
            run_id=self.run,
        )
        self.assertEqual(self.recorder.finish()[0].input_tokens, 4)
        from app.modules.conversations.usage import normalize_usage

        for data in ({"input_tokens": True}, {"input_tokens": -1}, {"input_tokens": "3"}):
            self.assertEqual(normalize_usage(data), (None, None, None))

    def test_failure_and_stopped(self):
        self.recorder.on_llm_error(RuntimeError("secret"), run_id=self.run)
        self.assertEqual(self.recorder.finish()[0].status, "failed")
        self.assertNotIn("secret", self.recorder.finish()[0].model_dump_json())

    def test_sealed_late_callbacks(self):
        row = self.recorder.finish()[0]
        self.assertEqual(row.status, "stopped")
        self.recorder.on_llm_end(
            self.result({"input_tokens": 2, "output_tokens": 3, "total_tokens": 5}), run_id=self.run
        )
        self.assertIsNone(self.recorder.finish()[0].total_tokens)
        self.assertGreaterEqual(row.duration_ms, 0)


if __name__ == "__main__":
    if importlib.util.find_spec("app.modules.conversations.usage") is None:
        raise SystemExit("待保存：ModelUsageRecorder 尚未接入，未进行功能验收。")
    unittest.main()
