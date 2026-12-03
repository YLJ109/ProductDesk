"""收集模型调用元信息，不保存提示词、回答或异常文本。"""

import json
from threading import RLock
from time import perf_counter
from typing import Literal
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import convert_to_openai_messages
from pydantic import BaseModel, ConfigDict, Field


class ModelCallUsage(BaseModel):
    """一次应用层模型调用；供应商未返回的用量保持未知。"""

    model_config = ConfigDict(extra="forbid")

    run_id: UUID
    provider: str
    model: str
    status: Literal["completed", "failed", "stopped"]
    duration_ms: int = Field(ge=0, strict=True)
    input_tokens: int | None = Field(default=None, ge=0, strict=True)
    output_tokens: int | None = Field(default=None, ge=0, strict=True)
    total_tokens: int | None = Field(default=None, ge=0, strict=True)


def normalize_usage(data):
    """只接受供应商返回的非负整数，不推算缺失字段。"""
    if not isinstance(data, dict):
        return None, None, None

    values = []
    for current, legacy in (
        ("input_tokens", "prompt_tokens"),
        ("output_tokens", "completion_tokens"),
        ("total_tokens", "total_tokens"),
    ):
        value = data.get(current, data.get(legacy))
        values.append(value if type(value) is int and value >= 0 else None)
    return tuple(values)


class ModelUsageRecorder(BaseCallbackHandler):
    """按回调编号去重，允许并行回调，结束后封存结果。"""

    raise_error = True

    def __init__(self, provider: str, model: str, *, budget=None, max_output_tokens=0):
        self.provider = provider
        self.model = model
        self.budget = budget
        self.max_output_tokens = max_output_tokens
        self._lock = RLock()
        self._pending = {}
        self._finished = {}
        self._sealed = None

    def _start(self, run_id):
        with self._lock:
            if self._sealed is None and run_id not in self._pending and run_id not in self._finished:
                self._pending[run_id] = perf_counter()

    def _end(self, run_id, status, usage=None):
        with self._lock:
            if self._sealed is not None:
                return
            started = self._pending.pop(run_id, None)
            if started is None:
                return

            input_tokens, output_tokens, total_tokens = normalize_usage(usage)
            self._finished[run_id] = ModelCallUsage(
                run_id=run_id,
                provider=self.provider,
                model=self.model,
                status=status,
                duration_ms=max(0, round((perf_counter() - started) * 1000)),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
            )

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        """忽略输入内容，只记录调用开始。"""
        if self.budget is not None:
            # 仅计模型可见消息；artifact、用量及调试元数据不进入模型输入。
            payload = [convert_to_openai_messages(batch) for batch in messages]
            size = len(
                json.dumps([payload, kwargs.get("invocation_params", {})], ensure_ascii=False, default=str).encode()
            )
            params = kwargs.get("invocation_params", {})
            limits = [params.get(key) for key in ("max_tokens", "max_completion_tokens")]
            output_limit = max([self.max_output_tokens] + [n for n in limits if type(n) is int and n > 0])
            self.budget.reserve(run_id, size, output_limit)
        self._start(run_id)

    def on_llm_start(self, serialized, prompts, *, run_id, **kwargs):
        """兼容普通语言模型的开始回调。"""
        self._start(run_id)

    def on_llm_end(self, response, *, run_id, **kwargs):
        """优先读取标准用量，再兼容旧版汇总字段。"""
        usage = None
        if len(response.generations) == 1 and response.generations[0]:
            message = getattr(response.generations[0][0], "message", None)
            usage = getattr(message, "usage_metadata", None)

        if usage is None and isinstance(response.llm_output, dict):
            usage = response.llm_output.get("token_usage")

        self._end(run_id, "completed", usage)

    def on_llm_error(self, error, *, run_id, **kwargs):
        """普通异常记失败，取消等中断记停止，不保存异常文本。"""
        self._end(run_id, "failed" if isinstance(error, Exception) else "stopped")

    def finish(self) -> list[ModelCallUsage]:
        """未完成调用记停止；迟到回调不能覆盖最终结果。"""
        with self._lock:
            if self._sealed is None:
                for run_id in list(self._pending):
                    self._end(run_id, "stopped")
                self._sealed = list(self._finished.values())
            return [record.model_copy(deep=True) for record in self._sealed]
