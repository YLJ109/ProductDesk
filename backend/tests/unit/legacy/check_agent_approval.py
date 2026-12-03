"""官方暂停恢复检查；--live 在 PostgreSQL 关闭重开连接后恢复，不创建售后单。"""

import argparse
import asyncio
import unittest
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import ValidationError

from app.modules.agent import graph
from app.modules.agent.exceptions import AgentRunConflictError


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.config = {"configurable": {"thread_id": str(uuid4())}}
        self.values = {"draft_id": str(uuid4()), "draft_version": 3}
        self.flow = graph.create_approval_graph(InMemorySaver())

    def pause(self):
        result = self.flow.invoke(self.values, self.config)
        self.assertEqual(result["__interrupt__"][0].value, self.values)
        self.assertEqual(self.flow.get_state(self.config).next, ("approval",))
        return result

    def test_pause_exposes_fixed_draft_without_decision(self):
        result = self.pause()
        self.assertIsNone(result.get("decision"))

    def test_confirm_and_cancel_use_same_thread(self):
        for decision in ("confirm", "cancel"):
            with self.subTest(decision=decision):
                self.config = {"configurable": {"thread_id": str(uuid4())}}
                self.pause()
                result = self.flow.invoke(Command(resume={"decision": decision, "draft_version": 3}), self.config)
                self.assertEqual(result["decision"], decision)
                self.assertEqual(self.flow.get_state(self.config).next, ())

    def test_wrong_version_is_rejected(self):
        self.pause()
        with self.assertRaises(AgentRunConflictError):
            self.flow.invoke(Command(resume={"decision": "confirm", "draft_version": 2}), self.config)
        self.assertIsNone(self.flow.get_state(self.config).values.get("decision"))

    def test_native_schema_rejects_invalid_resume_and_allows_retry(self):
        self.pause()
        with self.assertRaises(ValidationError):
            self.flow.invoke(Command(resume={"decision": "delete", "draft_version": 3}), self.config)
        result = self.flow.invoke(Command(resume={"decision": "cancel", "draft_version": 3}), self.config)
        self.assertEqual(result["decision"], "cancel")

    def test_no_checkpointer_is_rejected(self):
        with self.assertRaises(ValueError):
            graph.create_approval_graph(None)


async def check_live():
    from app.db.checkpoints import async_checkpointer

    # 仅测试使用随机线程；业务接入时必须使用已鉴权的 AgentRun.id。
    thread_id = f"p7-approval-test-{uuid4()}"
    config = {"configurable": {"thread_id": thread_id}}
    values = {"draft_id": str(uuid4()), "draft_version": 3}
    try:
        async with async_checkpointer() as saver:
            result = await graph.create_approval_graph(saver).ainvoke(values, config)
            assert result["__interrupt__"][0].value == values
        async with async_checkpointer() as saver:
            flow = graph.create_approval_graph(saver)
            assert (await flow.aget_state(config)).next == ("approval",)
            result = await flow.ainvoke(Command(resume={"decision": "confirm", "draft_version": 3}), config)
            assert result["decision"] == "confirm"
        async with async_checkpointer() as saver:
            snapshot = await graph.create_approval_graph(saver).aget_state(config)
            assert snapshot.next == () and snapshot.values["decision"] == "confirm"
        print("通过：真实 PostgreSQL 暂停、关闭重开连接恢复、再次重开读取最终决定。")
    finally:
        async with async_checkpointer() as saver:
            await saver.adelete_thread(thread_id)
        print("本次专属测试检查点已清理；没有查询或创建业务草稿和售后单。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="额外验证真实 PostgreSQL 暂停恢复")
    args = parser.parse_args()
    if not hasattr(graph, "create_approval_graph"):
        raise SystemExit("请先保存 AgentApprovalState、graph.py 导入和 create_approval_graph。")
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ApprovalTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.live:
        with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
            runner.run(check_live())


if __name__ == "__main__":
    main()
