"""收集服务端执行边界，不记录模型输入或工具实参。"""

from contextlib import contextmanager
from threading import RLock
from time import perf_counter
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler

from app.modules.conversations.schemas import ExecutionTrace


class ExecutionRecorder(BaseCallbackHandler):
    """每轮独立计时；回调线程与异步生成共用受锁保护的记录。"""

    def __init__(self):
        self._lock = RLock()
        self._started = perf_counter()
        self._records = {}
        self._final = None

    def start(self, key, kind):
        with self._lock:
            if self._final is None and key not in self._records and len(self._records) < 100:
                self._records[key] = {"kind": kind, "start": perf_counter(), "status": None, "duration_ms": 0}

    def end(self, key, status="completed"):
        with self._lock:
            record = self._records.get(key)
            if self._final is None and record is not None and record["status"] is None:
                record["status"] = status
                record["duration_ms"] = max(0, round((perf_counter() - record["start"]) * 1000))

    @contextmanager
    def step(self, kind):
        """包裹检索和校验等没有模型回调的实际操作。"""
        key = uuid4()
        self.start(key, kind)
        try:
            yield
        except BaseException as exc:
            self.end(key, "failed" if isinstance(exc, Exception) else "stopped")
            raise
        else:
            self.end(key)

    def snapshot(self):
        with self._lock:
            if self._final is not None:
                return self._final
            steps = []
            for record in self._records.values():
                if record["status"] is None:
                    break
                steps.append({"sequence": len(steps) + 1, **{k: record[k] for k in ("kind", "status", "duration_ms")}})
            return ExecutionTrace(steps=steps, total_duration_ms=max(0, round((perf_counter() - self._started) * 1000)))

    def finish(self, status):
        """封存摘要；取消后迟到的回调不得改写最终记录。"""
        with self._lock:
            if self._final is None:
                for key in self._records:
                    self.end(key, "stopped" if status == "completed" else status)
                self._final = self.snapshot()
            return self._final

    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs):
        self.start(run_id, "routing" if (metadata or {}).get("langgraph_node") == "router" else "model")

    def on_llm_start(self, serialized, prompts, *, run_id, **kwargs):
        self.start(run_id, "model")

    def on_llm_end(self, response, *, run_id, **kwargs):
        self.end(run_id)

    def on_llm_error(self, error, *, run_id, **kwargs):
        self.end(run_id, "failed" if isinstance(error, Exception) else "stopped")

    def on_tool_start(self, serialized, input_str, *, run_id, **kwargs):
        self.start(run_id, "tool")

    def on_tool_end(self, output, *, run_id, **kwargs):
        self.end(run_id)

    def on_tool_error(self, error, *, run_id, **kwargs):
        self.end(run_id, "failed" if isinstance(error, Exception) else "stopped")
