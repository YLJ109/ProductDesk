"""执行轨迹数据契约检查；--preview 仅预演结构，不修改业务文件或数据库。"""

import argparse
import inspect
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from pydantic import ValidationError

from app.modules.conversations import schemas, service
from app.modules.conversations.models.message import Message

PROPOSED_SCHEMA = '''
class ExecutionStep(BaseModel):
    """已结束的真实执行步骤，不保存模型思考或工具参数。"""

    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(ge=1, strict=True)
    kind: Literal["routing", "model", "tool", "rewrite", "retrieval", "validation"]
    status: Literal["completed", "failed", "stopped"]
    duration_ms: int = Field(ge=0, strict=True)


class ExecutionTrace(BaseModel):
    """消息执行摘要；旧消息没有可追溯的耗时。"""

    model_config = ConfigDict(extra="forbid")

    steps: list[ExecutionStep] = Field(default_factory=list, max_length=100)
    total_duration_ms: int | None = Field(default=None, ge=0, strict=True)

    @model_validator(mode="after")
    def validate_steps(self):
        """步骤按实际开始顺序编号，禁止重复或缺号。"""
        if [step.sequence for step in self.steps] != list(range(1, len(self.steps) + 1)):
            raise ValueError("执行步骤编号必须从 1 开始连续递增")
        if self.steps and self.total_duration_ms is None:
            raise ValueError("有执行步骤时必须提供总耗时")
        return self
'''


class TraceContractTests(unittest.TestCase):
    def sample(self, **changes):
        return {"sequence": 1, "kind": "routing", "status": "completed", "duration_ms": 12, **changes}

    def test_old_messages_have_unknown_duration(self):
        value = schemas.ExecutionTrace.model_validate({})
        self.assertEqual(value.steps, [])
        self.assertIsNone(value.total_duration_ms)

    def test_json_round_trip_preserves_interrupted_step(self):
        value = schemas.ExecutionTrace(steps=[self.sample(status="stopped")], total_duration_ms=20)
        self.assertEqual(schemas.ExecutionTrace.model_validate_json(value.model_dump_json()), value)

    def test_rejects_invalid_or_sensitive_fields(self):
        for changes in (
            {"duration_ms": -1},
            {"duration_ms": True},
            {"status": "running"},
            {"kind": "secret-tool-name"},
            {"arguments": {"token": "example"}},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                schemas.ExecutionTrace(steps=[self.sample(**changes)], total_duration_ms=20)

    def test_requires_duration_and_ordered_unique_sequence(self):
        for steps, duration in (
            ([self.sample()], None),
            ([self.sample(sequence=2)], 20),
            ([self.sample(), self.sample()], 20),
        ):
            with self.subTest(steps=steps), self.assertRaises(ValidationError):
                schemas.ExecutionTrace(steps=steps, total_duration_ms=duration)

    def test_bounded_records(self):
        with self.assertRaises(ValidationError):
            schemas.ExecutionTrace(steps=[self.sample(sequence=n) for n in range(1, 102)], total_duration_ms=20)


class SavedImplementationTests(unittest.TestCase):
    def test_model_and_history_contract(self):
        self.assertIn("execution_trace", Message.__table__.columns)
        self.assertIn("execution_trace", schemas.MessageRead.model_fields)
        self.assertIn("execution_trace", inspect.signature(service.finish_turn).parameters)

    def finish(self, status):
        session = Mock()
        session.begin.return_value = nullcontext()
        message = SimpleNamespace(role="assistant", status=status, execution_trace={})
        conversation = SimpleNamespace(id=uuid4())
        trace = schemas.ExecutionTrace(steps=[TraceContractTests().sample()], total_duration_ms=20)
        scope = {
            key: uuid4() for key in ("workspace_id", "knowledge_base_id", "user_id", "conversation_id", "request_id")
        }
        with (
            patch.object(service.repository, "get_conversation", return_value=conversation),
            patch.object(service.repository, "get_request_messages", return_value=[message]),
        ):
            result = service.finish_turn(session, **scope, content="answer", status="completed", execution_trace=trace)
        return result, message, trace

    def test_finish_saves_trace_with_answer(self):
        result, message, trace = self.finish("generating")
        self.assertTrue(result)
        self.assertEqual(message.execution_trace, trace.model_dump(mode="json"))
        self.assertEqual(message.content, "answer")

    def test_duplicate_finish_does_not_overwrite_trace(self):
        result, message, _ = self.finish("completed")
        self.assertFalse(result)
        self.assertEqual(message.execution_trace, {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.preview:
        from pydantic import model_validator

        namespace = {**vars(schemas), "model_validator": model_validator}
        exec(compile(PROPOSED_SCHEMA, "<trace-contract-preview>", "exec"), namespace)
        schemas.ExecutionStep = namespace["ExecutionStep"]
        schemas.ExecutionTrace = namespace["ExecutionTrace"]
        print("PREVIEW: 仅检查拟交付数据结构；不验证数据库或业务保存。", flush=True)
    elif not hasattr(schemas, "ExecutionTrace"):
        raise SystemExit("尚未保存本批 ExecutionTrace，请先完成 schemas/model/service 和迁移代码。")
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TraceContractTests)
    if not args.preview:
        suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(SavedImplementationTests))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
