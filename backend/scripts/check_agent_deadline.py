"""P7 总时限离线验收；--preview 仅在内存加载待手写包装器，不修改业务文件。"""

import argparse
import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.modules.agent import service
from app.modules.agent.exceptions import AgentLimitError

WRAPPER = '''async def stream_agent(
    question: str,
    *,
    workspace_id: UUID,
    user_id: UUID,
    knowledge_base_id: UUID,
    history: list[tuple[str, str]] | None = None,
    product_id: UUID | None = None,
) -> AsyncIterator[tuple[str, dict | list[dict]]]:
    """所有生成步骤共享截止时间，不因收到新片段而重新计时。"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + get_settings().agent_generation_timeout_seconds
    async with aclosing(
        _stream_agent(
            question, workspace_id=workspace_id, user_id=user_id,
            knowledge_base_id=knowledge_base_id, history=history, product_id=product_id,
        )
    ) as events:
        while True:
            if loop.time() >= deadline:
                raise AgentLimitError("本轮处理已超时，请缩小问题范围后重试")
            timer = asyncio.timeout_at(deadline)
            try:
                async with timer:
                    event = await anext(events)
            except StopAsyncIteration:
                if timer.expired() or loop.time() >= deadline:
                    raise AgentLimitError("本轮处理已超时，请缩小问题范围后重试") from None
                return
            except TimeoutError as exc:
                if not timer.expired():
                    raise
                raise AgentLimitError("本轮处理已超时，请缩小问题范围后重试") from exc
            if timer.expired() or loop.time() >= deadline:
                raise AgentLimitError("本轮处理已超时，请缩小问题范围后重试")
            yield event
'''


class DeadlineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.scope = dict(workspace_id=uuid4(), user_id=uuid4(), knowledge_base_id=uuid4())
        setting = patch.object(
            service, "get_settings", return_value=SimpleNamespace(agent_generation_timeout_seconds=0.06)
        )
        setting.start()
        self.addCleanup(setting.stop)

    async def test_normal_events(self):
        async def events(*args, **kwargs):
            yield "delta", {"text": "正常"}

        with patch.object(service, "_stream_agent", events):
            self.assertEqual(
                [item async for item in service.stream_agent("问题", **self.scope)], [("delta", {"text": "正常"})]
            )

    async def test_wait_timeout_closes_generator(self):
        closed = []

        async def events(*args, **kwargs):
            try:
                await asyncio.sleep(1)
                yield "delta", {"text": "迟到"}
            finally:
                closed.append(True)

        with patch.object(service, "_stream_agent", events):
            with self.assertRaises(AgentLimitError):
                await anext(service.stream_agent("问题", **self.scope))
        self.assertEqual(closed, [True])

    async def test_chunks_do_not_reset_budget(self):
        async def events(*args, **kwargs):
            while True:
                await asyncio.sleep(0.02)
                yield "delta", {"text": "片段"}

        items = []
        with patch.object(service, "_stream_agent", events):
            with self.assertRaises(AgentLimitError):
                async for item in service.stream_agent("问题", **self.scope):
                    items.append(item)
        self.assertLess(len(items), 5)

    async def test_inner_timeout_is_not_relabelled(self):
        async def events(*args, **kwargs):
            raise TimeoutError("工具自身超时")
            yield

        with patch.object(service, "_stream_agent", events):
            with self.assertRaisesRegex(TimeoutError, "工具自身"):
                await anext(service.stream_agent("问题", **self.scope))

    async def test_late_result_after_cancel_is_discarded(self):
        async def events(*args, **kwargs):
            try:
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                yield "draft", {"id": "late"}

        with patch.object(service, "_stream_agent", events):
            with self.assertRaises(AgentLimitError):
                await anext(service.stream_agent("问题", **self.scope))

    async def test_cancelled_source_cannot_finish_as_success(self):
        async def events(*args, **kwargs):
            yield "delta", {"text": "部分回答"}
            try:
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                return

        with patch.object(service, "_stream_agent", events):
            stream = service.stream_agent("问题", **self.scope)
            await anext(stream)
            with self.assertRaises(AgentLimitError):
                await anext(stream)

    async def test_closing_after_first_chunk_closes_source(self):
        closed = []

        async def events(*args, **kwargs):
            try:
                yield "delta", {"text": "首段"}
                await asyncio.sleep(1)
            finally:
                closed.append(True)

        with patch.object(service, "_stream_agent", events):
            stream = service.stream_agent("问题", **self.scope)
            await anext(stream)
            await stream.aclose()
        self.assertEqual(closed, [True])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.preview:
        if not hasattr(service, "_stream_agent"):
            service._stream_agent = service.stream_agent
        exec(WRAPPER, service.__dict__)
        print("内存预演：不代表用户已保存实现。", flush=True)
    elif not all(hasattr(service, name) for name in ("stream_agent", "_stream_agent")):
        raise SystemExit(
            "实现尚未完整保存：service.py 必须同时有 stream_agent 公共入口与 _stream_agent 原实现。请补齐后再验收；--preview 仅用于内存预演。"
        )
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DeadlineTests))
    if not result.wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
