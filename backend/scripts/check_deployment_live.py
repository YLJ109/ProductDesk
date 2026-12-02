"""只验收 productdesk-p8 隔离容器；可选故障演练不会停止开发服务。"""

import argparse
import json
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = [
    "docker",
    "compose",
    "-p",
    "productdesk-p8",
    "-f",
    "deploy/app/compose.yaml",
    "--env-file",
    "deploy/app/.env",
]


def compose(*args, source=None):
    """只操作固定的本批隔离项目，命令失败返回错误。"""
    result = subprocess.run(
        COMPOSE + list(args), cwd=ROOT, input=source, text=True, encoding="utf-8", capture_output=True, timeout=90
    )
    if result.returncode:
        raise RuntimeError(f"容器检查失败：{args[0]}；请查看该服务日志")
    return result.stdout


def wait_ready(client):
    """有界等待测试服务就绪，不改变依赖超时配置。"""
    for _ in range(20):
        try:
            if client.get("/health/ready").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    raise AssertionError("隔离 API 未就绪")


def main():
    """验证真实容器、共享存储、队列以及独立依赖故障表现。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--fault", action="store_true")
    args = parser.parse_args()
    containers = [json.loads(line) for line in compose("ps", "--format", "json").splitlines() if line]
    assert len(containers) == 7 and all(item["Project"] == "productdesk-p8" for item in containers)
    with httpx.Client(base_url="http://localhost:8088", trust_env=False, timeout=8) as client:
        wait_ready(client)
        assert client.get("/support/knowledge").status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401
        assert client.get("/health/live").status_code == 200
        print("真实容器通过：页面、未登录拒绝、存活/就绪。", flush=True)
        source = """from app.db.session import engine
from sqlalchemy import text
from alembic.config import Config
from alembic.script import ScriptDirectory
with engine.connect() as c:
    assert c.execute(text('select version_num from alembic_version')).scalar() == ScriptDirectory.from_config(Config('alembic.ini')).get_current_head()
    assert c.execute(text("select to_regclass('agent_checkpoints.checkpoints')")).scalar()
print('migration and checkpoints verified')
"""
        compose("exec", "-T", "api", "python", "-", source=source)
        pong = compose(
            "exec", "-T", "api", "celery", "-A", "app.jobs.celery_app:celery_app", "inspect", "ping", "--timeout", "8"
        )
        assert "parser@" in pong and "maintenance@" in pong
        filename = f"/data/storage/p8-probe-{uuid4().hex}.txt"
        try:
            compose(
                "exec",
                "-T",
                "api",
                "python",
                "-c",
                f"from pathlib import Path; Path({filename!r}).write_text('shared-volume')",
            )
            compose(
                "exec",
                "-T",
                "worker",
                "python",
                "-c",
                f"from pathlib import Path; assert Path({filename!r}).read_text() == 'shared-volume'",
            )
        finally:
            compose(
                "exec",
                "-T",
                "api",
                "python",
                "-c",
                f"from pathlib import Path; Path({filename!r}).unlink(missing_ok=True)",
            )
        print("真实容器通过：迁移、检查点、两类 Worker 响应、共享文件读写。", flush=True)
        if args.fault:
            for service in ("redis", "postgres"):
                try:
                    compose("stop", service)
                    assert client.get("/health/live").status_code == 200
                    started = time.monotonic()
                    response = client.get("/health/ready", timeout=30)
                    duration = time.monotonic() - started
                    assert response.status_code == 503
                    assert "password" not in response.text.lower()
                finally:
                    compose("start", service)
                wait_ready(client)
                print(
                    f"隔离故障演练通过：{service} 存活 200 / 就绪 503（{duration:.2f}s），恢复后就绪 200。", flush=True
                )


if __name__ == "__main__":
    main()
