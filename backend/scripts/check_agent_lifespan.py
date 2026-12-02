"""检查 FastAPI 检查点生命周期；--live 额外连接真实 PostgreSQL，只读。"""

import argparse
import asyncio
import unittest
from contextlib import asynccontextmanager
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from uvicorn import Config

from app import main as application


def client():
    """测试与启动入口使用同一种可兼容 Psycopg 的事件循环。"""
    return TestClient(application.app, backend_options={"loop_factory": asyncio.SelectorEventLoop})


class LifespanTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.saver = object()

        @asynccontextmanager
        async def fake_checkpointer():
            self.events.append("open")
            try:
                yield self.saver
            finally:
                self.events.append("close")

        replacement = patch.object(application, "async_checkpointer", fake_checkpointer)
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_startup_shares_one_resource_and_shutdown_clears_it(self):
        with client() as api:
            self.assertIs(application.app.state.checkpointer, self.saver)
            self.assertEqual(api.get("/health").status_code, 200)
            self.assertEqual(api.get("/health").status_code, 200)
            self.assertEqual(self.events, ["open"])
        self.assertEqual(self.events, ["open", "close"])
        self.assertFalse(hasattr(application.app.state, "checkpointer"))

    def test_body_failure_still_releases_resource(self):
        with self.assertRaisesRegex(RuntimeError, "模拟使用失败"):
            with client():
                raise RuntimeError("模拟使用失败")
        self.assertEqual(self.events, ["open", "close"])
        self.assertFalse(hasattr(application.app.state, "checkpointer"))

    def test_failed_startup_does_not_leave_state(self):
        @asynccontextmanager
        async def failed():
            raise RuntimeError("模拟连接失败")
            yield  # pragma: no cover

        with patch.object(application, "async_checkpointer", failed):
            with self.assertRaisesRegex(RuntimeError, "模拟连接失败"):
                with client():
                    self.fail("初始化失败后不应进入服务阶段")
        self.assertFalse(hasattr(application.app.state, "checkpointer"))

    def test_start_command_selects_compatible_loop(self):
        with patch("uvicorn.run") as start:
            application.main()
        loop = start.call_args.kwargs.get("loop")
        self.assertEqual(loop, "asyncio:SelectorEventLoop")
        self.assertIs(Config(application.app, loop=loop).get_loop_factory(), asyncio.SelectorEventLoop)


def check_live():
    """真实应用生命周期只读检查官方表，并确认关闭连接池。"""
    with client() as api:
        saver = application.app.state.checkpointer
        pool = saver.conn
        result = api.portal.call(saver.aget_tuple, {"configurable": {"thread_id": f"p7-probe-{uuid4()}"}})
        assert result is None
        assert api.get("/health").status_code == 200
        assert not pool.closed
    assert pool.closed and not hasattr(application.app.state, "checkpointer")
    print("通过：真实 FastAPI 生命周期、PostgreSQL 检查点只读与连接池关闭；未验证业务图恢复。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="额外执行真实 PostgreSQL 只读检查")
    args = parser.parse_args()
    if not hasattr(application, "lifespan") or not hasattr(application, "async_checkpointer"):
        raise SystemExit("请先保存 main.py 的导入、lifespan、FastAPI 注册和 Uvicorn loop 参数。")
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(LifespanTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.live:
        check_live()


if __name__ == "__main__":
    main()
