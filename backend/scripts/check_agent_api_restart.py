"""独立 API 实际重启后通过 HTTP 恢复审批；只使用专属测试业务记录。"""

import asyncio
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.modules.agent import approval
from app.modules.agent.exceptions import AgentRunConflictError
from app.modules.agent.schemas import AgentApprovalResult, AgentRunRead
from scripts.manage_p5_demo import api_client
from tests.unit.legacy.check_message_approval import check_live


class TestAPI:
    """仅管理自己创建的无重载子进程，固定独立端口用于重启验证。"""

    def __init__(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.process = None
        self.pids = []
        self.backend = Path(__file__).resolve().parents[1]
        self.artifacts = self.backend / "test-artifacts" / "p7-api-restart"
        self.artifacts.mkdir(parents=True, exist_ok=True)
        self.log = (self.artifacts / f"{uuid4().hex}.log").open("w", encoding="utf-8")

    def stop(self):
        if self.process is not None:
            if self.process.poll() is None:
                self.process.terminate()
            self.process.wait(timeout=15)
            self.process = None

    def start(self):
        self.stop()
        self.process = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-u", "-c", f"from scripts.serve_api import main; main(port={self.port})"],
            cwd=self.backend,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            stdout=self.log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.pids.append(self.process.pid)
        with httpx.Client(base_url=self.url, timeout=2, trust_env=False) as client:
            deadline = monotonic() + 30
            while monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError("测试 API 启动退出，请检查专属日志")
                try:
                    if client.get("/health").status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                sleep(0.2)
        raise TimeoutError("测试 API 未就绪")


async def main():
    """复用已验证夹具，父进程适配 HTTP，子进程业务与鉴权不打补丁。"""
    api = TestAPI()
    events = []
    waiting_seen = False
    completed_seen = False

    def request(operation, scope, payload, run_id=None):
        prefix = (
            f"/api/v1/workspaces/{scope['workspace_id']}/knowledge-bases/"
            f"{scope['knowledge_base_id']}/agent/conversations/{scope['conversation_id']}"
        )
        endpoint = f"{prefix}/approval" if operation == "prepare" else f"{prefix}/runs/{run_id}/resume"
        with api_client(scope["workspace_id"], base_url=api.url) as client:
            response = client.post(endpoint, json=payload)
        events.append({"operation": operation, "pid": api.process.pid, "http_status": response.status_code})
        if response.status_code == 409:
            raise AgentRunConflictError("HTTP 409：审批状态冲突")
        response.raise_for_status()
        schema = AgentRunRead if operation == "prepare" else AgentApprovalResult
        return schema.model_validate(response.json())

    async def prepare(saver, *, request_id, **scope):
        nonlocal waiting_seen
        if waiting_seen:
            await asyncio.to_thread(api.start)
            waiting_seen = False
            print("已重启专属 API：通过原请求编号找回等待审批", flush=True)
        result = await asyncio.to_thread(request, "prepare", scope, {"request_id": str(request_id)})
        if result.status == "waiting" and len(api.pids) == 1:
            waiting_seen = True
        return result

    async def resume(saver, data, *, run_id, **scope):
        nonlocal completed_seen
        result = await asyncio.to_thread(request, "resume", scope, data.model_dump(mode="json"), run_id)
        repeated = await asyncio.to_thread(request, "resume", scope, data.model_dump(mode="json"), run_id)
        assert repeated.ticket.id == result.ticket.id
        completed_seen = True
        await asyncio.to_thread(api.start)
        print("确认与重复确认返回同一工单；再次重启专属 API 读取完成状态", flush=True)
        return result

    try:
        await asyncio.to_thread(api.start)
        with (
            patch.object(approval, "prepare_message_approval", prepare),
            patch.object(approval, "resume_approval", resume),
        ):
            await check_live()
        assert completed_seen and len(api.pids) == 3 and len(set(api.pids)) == 3
        report = {
            "passed": True,
            "pids": api.pids,
            "events": events,
            "fixture_cleanup": "passed",
            "scope": "real HTTP API restart, PostgreSQL checkpoints, auth and CSRF; no model or Worker",
        }
        (api.artifacts / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("通过：实际 API 两次重启、等待恢复、重复确认同一工单、终态读取与夹具清理。", flush=True)
    finally:
        await asyncio.to_thread(api.stop)
        api.log.close()
        print("本次专属 API 进程已停止；用户 API/Worker 未操作。", flush=True)


if __name__ == "__main__":
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(main())
