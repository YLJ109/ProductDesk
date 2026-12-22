"""统一启动本地 API、普通 Worker、维护 Worker 和 Beat。"""

import argparse
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.parse import urlsplit

BACKEND = Path(__file__).resolve().parents[1]
SERVICES = (
    ("API", ["scripts.serve_api"]),
    ("Worker", ["app.jobs.worker"]),
    ("Maintenance", ["app.jobs.worker", "--maintenance"]),
    ("Beat", ["app.jobs.beat"]),
)


def service_commands(python: Path, frontend: bool = False) -> list[tuple[str, list[str], Path]]:
    """直接启动入口进程，便于统一管理进程组。"""
    commands = [(name, [str(python), "-X", "utf8", "-u", "-m", *args], BACKEND) for name, args in SERVICES]
    if frontend:
        directory = BACKEND.parent / "frontend"
        vite = directory / "node_modules" / "vite" / "bin" / "vite.js"
        node = shutil.which("node")
        if not node or not vite.is_file():
            raise SystemExit("缺少 Node.js 或前端依赖，请先在 frontend 目录运行 pnpm install。")
        commands.append(
            ("Frontend", [node, str(vite), "--host", "127.0.0.1", "--port", "5173", "--strictPort"], directory)
        )
    return commands


def check_ports(frontend: bool) -> None:
    """不抢占已有服务端口，也不自动停止其他进程。"""
    for port in [8000, 5173] if frontend else [8000]:
        for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            try:
                with socket.socket(family, socket.SOCK_STREAM) as connection:
                    connection.settimeout(0.5)
                    if connection.connect_ex((host, port)) == 0:
                        raise SystemExit(f"端口 {port}（{host}）已被占用，请先在对应服务终端按 Ctrl+C 停止。")
            except OSError:
                continue  # 某些环境未启用 IPv6，仍保留 IPv4 检查。


def infrastructure(docker: bool = False) -> None:
    """复用现有基础服务；不创建新的 PostgreSQL/Redis 数据卷。"""
    from app.core.config import get_settings

    settings = get_settings()
    broker = urlsplit(settings.celery_broker_url.get_secret_value())
    milvus = urlsplit(str(settings.milvus_uri))
    endpoints = [
        ("PostgreSQL", settings.db_host, settings.db_port),
        ("Redis", settings.redis_host, settings.redis_port),
        ("Broker", broker.hostname or "127.0.0.1", broker.port or 6379),
        ("Milvus", milvus.hostname or "127.0.0.1", milvus.port or 19530),
    ]
    if docker:
        available = subprocess.run(["docker", "info"], capture_output=True, check=False)
        if available.returncode:
            raise SystemExit("Docker 引擎未运行，请先打开 Docker Desktop，再运行 start.cmd -Docker。")
        result = subprocess.run(
            ["docker", "ps", "-a", "--format", "{{.Names}}"], capture_output=True, text=True, check=True
        )
        names = {"PostgreSQL": "productdesk-postgres", "Redis": "productdesk-redis", "Broker": "productdesk-redis"}
        for container_id in result.stdout.split():
            wanted = {
                str(port)
                for name, host, port in endpoints[:3]
                if host in ("localhost", "127.0.0.1") and names[name] == container_id
            }
            if not wanted:
                continue
            result = subprocess.run(
                ["docker", "inspect", "--format", "{{json .HostConfig.PortBindings}}", container_id],
                capture_output=True,
                text=True,
                check=True,
            )
            bindings = json.loads(result.stdout) or {}
            ports = {item["HostPort"] for values in bindings.values() for item in (values or [])}
            if wanted & ports:
                subprocess.run(["docker", "start", container_id], check=True)
        compose = BACKEND.parent / "deploy" / "milvus" / "compose.yaml"
        subprocess.run(["docker", "compose", "-f", str(compose), "up", "-d"], check=True)
    deadline = time.monotonic() + (60 if docker else 0)
    while True:
        missing = []
        for name, host, port in endpoints:
            try:
                with socket.create_connection((host, port), timeout=1):
                    pass
            except OSError:
                missing.append(f"{name} ({host}:{port})")
        if not missing:
            print("基础服务端口检查通过；账户权限及服务健康请看应用日志。", flush=True)
            return
        if time.monotonic() >= deadline:
            raise SystemExit("基础服务未就绪：" + "、".join(missing) + "。请启动现有容器，或运行 start.cmd -Docker。")
        time.sleep(2)


def process_exists(pid: int) -> bool:
    """通过 Windows 查询进程，不向 PID 发送信号。"""
    command = (
        "$ErrorActionPreference='Stop'; "
        f"Get-CimInstance Win32_Process -Filter 'ProcessId = {int(pid)}' | "
        "Select-Object -ExpandProperty ProcessId"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", command],
        capture_output=True,
        check=True,
        encoding="utf-8",
        errors="replace",
    )
    return bool(result.stdout.strip())


def check_beat_pid(remove_stale: bool = False) -> None:
    """仅清理由已确认退出的进程留下的 Beat PID 文件。"""
    pidfile = BACKEND / "runtime" / "celerybeat.pid"
    if not pidfile.exists():
        return
    original = pidfile.read_text(encoding="utf-8")
    try:
        pid = int(original.strip())
        if pid <= 0:
            raise ValueError
    except ValueError:
        raise SystemExit(f"Beat PID 文件内容无效，请检查：{pidfile}") from None
    if process_exists(pid):
        raise SystemExit(f"Beat PID 文件指向仍存活的进程 {pid}，已中止启动；请先检查原调度器。")
    if not remove_stale:
        print(f"发现已退出进程 {pid} 留下的 Beat PID 文件，正式启动时会清理。")
        return
    if pidfile.read_text(encoding="utf-8") != original:
        raise SystemExit("检查期间 Beat PID 文件发生变化，已中止启动，请重试。")
    pidfile.unlink()
    print(f"已清理失效的 Beat PID 文件（原进程 {pid} 已退出）。")


def existing_processes() -> list[dict]:
    """只识别本项目虚拟环境启动的后端入口。"""
    command = (
        "Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python(w)?\\.exe$' } | "
        "Select-Object ProcessId,CommandLine | ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", command],
        capture_output=True,
        check=True,
        encoding="utf-8",
        errors="replace",
    )
    processes = json.loads(result.stdout.strip() or "[]")
    if isinstance(processes, dict):
        processes = [processes]
    root = str(BACKEND).lower().replace("/", "\\") + "\\"
    found = []
    for process in processes:
        command_line = (process.get("CommandLine") or "").lower().replace("/", "\\")
        if root in command_line and any(
            module in command_line for module in ("app.main", "scripts.serve_api", "app.jobs.worker", "app.jobs.beat")
        ):
            found.append(process)
    return found


def relay(name: str, process: subprocess.Popen, logfile) -> None:
    """为控制台日志标记服务名，并保存本次日志。"""
    for line in process.stdout:
        logfile.write(line)
        logfile.flush()
        print(f"[{name}] {line}", end="", flush=True)


def stop_children(children: list[tuple[str, subprocess.Popen]]) -> None:
    """只停止本次脚本创建的进程组。"""
    for name, process in reversed(children):
        if process.poll() is None:
            print(f"正在停止 {name}…", flush=True)
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT)
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + 10
    for name, process in reversed(children):
        try:
            process.wait(timeout=max(0.1, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            # 仅清理本次启动且仍存活的进程树，包括 API reload 子进程。
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, check=False)
            process.wait(timeout=5)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只检查运行环境和重复进程，不启动服务")
    parser.add_argument("--frontend", action="store_true", help="同时启动前端，端口固定为 5173")
    parser.add_argument(
        "--docker", action="store_true", help="先启动绑定配置端口的现有数据库/Redis容器及Milvus Compose"
    )
    parser.add_argument("--window", action="store_true", help="关闭启动窗口时停止本次服务")
    parser.add_argument("--owner", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.window and not args.check:
        from scripts.launch_window import follow

        raise SystemExit(follow())
    if sys.platform != "win32":
        raise SystemExit("此启动脚本适用于 Windows。")
    python = BACKEND / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise SystemExit("缺少 backend/.venv，请先在 backend 目录运行 uv sync。")
    commands = service_commands(python, args.frontend)
    existing = existing_processes()
    if existing:
        print("检测到本项目已有后端进程，请先在原终端按 Ctrl+C 停止，避免旧 Worker 抢任务：")
        for process in existing:
            print(f"PID {process['ProcessId']} | {process['CommandLine']}")
        raise SystemExit(1)
    check_ports(args.frontend)
    if args.check:
        infrastructure()
        check_beat_pid()
        print("环境检查通过：启动入口、依赖及基础服务端口可用；未验证账户权限和服务健康。")
        return

    import msvcrt

    runtime = BACKEND / "runtime"
    runtime.mkdir(exist_ok=True)
    with (runtime / "backend-launcher.lock").open("a+b") as lock, ExitStack() as resources:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise SystemExit("统一启动脚本已经运行，请使用原窗口。") from None

        check_beat_pid(remove_stale=True)

        def closed():
            return False

        if args.owner:
            from scripts.launch_window import manage

            closed = resources.enter_context(manage(args.owner, infrastructure, args.docker))
            if closed():
                return
        else:
            infrastructure(docker=args.docker)
        logdir = runtime / "launcher-logs" / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
        logdir.mkdir(parents=True)
        environment = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        children, threads, logs = [], [], []
        print(f"日志目录：{logdir}\n启动 {len(commands)} 个服务；按 Ctrl+C 全部停止。", flush=True)
        try:
            for name, command, directory in commands:
                logfile = (logdir / f"{name.lower()}.log").open("w", encoding="utf-8")
                logs.append(logfile)
                process = subprocess.Popen(
                    command,
                    cwd=directory,
                    env=environment,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                )
                children.append((name, process))
                thread = threading.Thread(target=relay, args=(name, process, logfile), daemon=True)
                threads.append(thread)
                thread.start()
            print("统一启动模式关闭 API 热重载；后端代码修改后请重启。", flush=True)
            print("启动命令已发出，API 地址：http://127.0.0.1:8000；是否就绪请看各服务日志。", flush=True)
            if args.frontend:
                print("前端地址：http://127.0.0.1:5173", flush=True)
            while not closed():
                for name, process in children:
                    if process.poll() is not None:
                        raise SystemExit(
                            f"{name} 已退出，退出码 {process.returncode}；其余服务将一起停止，请查看 {logdir}。"
                        )
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("\n收到控制台中断（Ctrl+C/控制台事件），正在停止本次服务；这不是业务任务异常。", flush=True)
        finally:
            stop_children(children)
            for thread in threads:
                thread.join(timeout=3)
            for logfile in logs:
                logfile.close()


if __name__ == "__main__":
    main()
