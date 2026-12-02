"""稳定 API 入口验收：独立端口和进程，不停止现有服务，不调用模型。"""

import os
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import httpx


def main():
    """在独立目录启动原 API，文件变化后不广播重载控制信号。"""
    backend = Path(__file__).resolve().parents[1]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="productdesk-api-check-") as directory:
        log_path = backend / "test-artifacts" / f"api-launcher-{uuid4().hex}.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log = log_path.open("w", encoding="utf-8")
        environment = {**os.environ, "PYTHONPATH": str(backend), "PYTHONIOENCODING": "utf-8"}
        process = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-u", "-c", f"from scripts.serve_api import main; main(port={port})"],
            cwd=directory,
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=2, trust_env=False) as client:
                deadline = monotonic() + 20
                while monotonic() < deadline:
                    if process.poll() is not None:
                        raise RuntimeError("独立 API 启动退出")
                    try:
                        response = client.get("/health")
                        if response.status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    sleep(0.3)
                else:
                    raise TimeoutError("独立 API 未就绪")
                pid = process.pid
                (Path(directory) / "edited.py").write_text("# 模拟开发目录文件变化\n", encoding="utf-8")
                sleep(1)
                assert process.poll() is None and process.pid == pid
                assert client.get("/health").status_code == 200
            print("通过：原应用在独立端口启动、检查点生命周期加载、文件变化后同一 API 进程持续响应。")
        except Exception:
            log.flush()
            print(log_path.read_text(encoding="utf-8"))
            raise
        finally:
            if process.poll() is None:
                if sys.platform == "win32":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
                else:
                    process.terminate()
            process.wait(timeout=10)
            log.close()
    print("仅本次 API 子进程及临时目录已清理；未验证控制台事件的操作系统级广播复现。")


if __name__ == "__main__":
    main()
