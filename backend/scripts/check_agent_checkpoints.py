"""真实检查点读写与连接关闭检查；不调用模型，不创建业务执行。"""

import asyncio
import sys
from typing import TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph


class State(TypedDict):
    """测试只存普通数据，不存数据库连接或密钥。"""

    count: int


def build_graph(saver):
    """简单图用于验证持久化，不引入任何模型。"""
    builder = StateGraph(State)
    builder.add_node("increment", lambda state: {"count": state["count"] + 1})
    builder.add_edge(START, "increment")
    builder.add_edge("increment", END)
    return builder.compile(checkpointer=saver)


async def check_async(config):
    """重新开池读取同步结果，再从异步路径更新。"""
    from app.db.checkpoints import async_checkpointer

    async with async_checkpointer() as saver:
        pool = saver.conn
        graph = build_graph(saver)
        state = await graph.aget_state(config)
        assert state.values == {"count": 2}, "异步路径无法读取已提交检查点"
        assert (await graph.ainvoke({"count": 5}, config))["count"] == 6
        missing = await graph.aget_state({"configurable": {"thread_id": str(uuid4())}})
        assert not missing.values, "不同 thread_id 读取了相同状态"
    assert pool.closed, "异步连接池没有关闭"
    print("通过 2/3：异步重开连接读取与写入、线程编号隔离、连接池关闭")


def main():
    from app.db.checkpoints import sync_checkpointer

    thread_id = f"p7-storage-test-{uuid4()}"
    config = {"configurable": {"thread_id": thread_id}}
    try:
        with sync_checkpointer() as saver:
            pool = saver.conn
            assert build_graph(saver).invoke({"count": 1}, config)["count"] == 2
        assert pool.closed, "同步连接池没有关闭"
        print("通过 1/3：同步图调用、检查点写入、连接池关闭")
        # Windows 的 Psycopg 异步连接使用 Selector 事件循环。
        factory = asyncio.SelectorEventLoop if sys.platform == "win32" else asyncio.new_event_loop
        with asyncio.Runner(loop_factory=factory) as runner:
            runner.run(check_async(config))
        with sync_checkpointer() as saver:
            assert build_graph(saver).get_state(config).values == {"count": 6}
        print("通过 3/3：再次打开同步连接可读取异步提交的最终状态")
    finally:
        with sync_checkpointer() as saver:
            saver.delete_thread(thread_id)
            assert saver.get_tuple(config) is None, "测试检查点清理失败"
        print("本次专属测试检查点已删除；官方表结构保留。")


if __name__ == "__main__":
    main()
