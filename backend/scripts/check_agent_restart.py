"""独立进程审批恢复验收；复用专属业务夹具，结束时精确清理。"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from unittest.mock import patch
from uuid import UUID

from app.modules.agent import approval
from app.modules.agent.exceptions import AgentRunConflictError
from app.modules.agent.schemas import AgentApprovalResult, AgentRunRead, AgentRunResume


async def child(operation):
    """每次进程创建自己的检查点池，不继承父进程内存。"""
    from app.db.checkpoints import async_checkpointer

    payload = json.loads(sys.stdin.read())
    scope = {key: UUID(value) for key, value in payload["scope"].items()}
    try:
        async with async_checkpointer() as saver:
            if operation == "prepare":
                result = await approval.prepare_message_approval(saver, request_id=UUID(payload["request_id"]), **scope)
            else:
                result = await approval.resume_approval(
                    saver, AgentRunResume.model_validate(payload["decision"]), run_id=UUID(payload["run_id"]), **scope
                )
        print(json.dumps({"pid": os.getpid(), "result": result.model_dump(mode="json")}))
    except AgentRunConflictError as exc:
        print(json.dumps({"pid": os.getpid(), "conflict": str(exc)}))


async def check_restart():
    """准备、恢复和重试均启动新进程，使用已有完整业务验收夹具。"""
    from tests.unit.legacy.check_message_approval import check_live

    processes = []

    async def invoke(operation, scope, **values):
        command = [sys.executable, "-X", "utf8", "-m", "scripts.check_agent_restart", "--child", operation]
        payload = json.dumps({"scope": {key: str(value) for key, value in scope.items()}, **values})
        # Windows SelectorEventLoop 不支持异步子进程，在线程中使用标准库运行。
        process = await asyncio.to_thread(
            subprocess.run, command, input=payload, capture_output=True, text=True, encoding="utf-8", timeout=45
        )
        if process.returncode:
            raise RuntimeError(process.stderr)
        result = json.loads(process.stdout)
        assert result["pid"] != os.getpid()
        processes.append(result["pid"])
        if "conflict" in result:
            raise AgentRunConflictError(result["conflict"])
        schema = AgentRunRead if operation == "prepare" else AgentApprovalResult
        return schema.model_validate(result["result"])

    async def prepare(saver, *, request_id, **scope):
        return await invoke("prepare", scope, request_id=str(request_id))

    async def resume(saver, data, *, run_id, **scope):
        return await invoke("resume", scope, run_id=str(run_id), decision=data.model_dump(mode="json"))

    with patch.object(approval, "prepare_message_approval", prepare), patch.object(approval, "resume_approval", resume):
        await check_live()
    assert len(processes) >= 5
    print(f"通过：{len(processes)} 次独立子进程启动并退出，跨进程找回同一执行、确认并读取终态。")
    print("未调用模型，未重启正在运行的 API/Worker；不是浏览器端到端验收。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", choices=("prepare", "resume"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(child(args.child) if args.child else check_restart())
