"""统一启动本地 API、普通 Worker、维护 Worker 和 Beat。"""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

BACKEND = Path(__file__).resolve().parents[1]
SERVICES = (
    ("API", ["app.main"]),
    ("Worker", ["app.jobs.worker"]),
    ("Maintenance", ["app.jobs.worker", "--maintenance"]),
    ("Beat", ["app.jobs.beat"]),
)


def process_exists(pid: int) -> bool:
    """通过 Windows 查询进程，不向 PID 发送信号。"""
    command = (
        "$ErrorActionPreference='Stop'; "
        f"Get-CimInstance Win32_Process -Filter 'ProcessId = {int(pid)}' | "
        "Select-Object -ExpandProperty ProcessId"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", command], capture_output=True,
        check=True, encoding="utf-8", errors="replace",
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
        ["powershell.exe", "-NoProfile", "-Command", command], capture_output=True, check=True,
        encoding="utf-8", errors="replace",
    )
    processes = json.loads(result.stdout.strip() or "[]")
    if isinstance(processes, dict):
        processes = [processes]
    root = str(BACKEND).lower().replace("/", "\\") + "\\"
    found = []
    for process in processes:
        command_line = (process.get("CommandLine") or "").lower().replace("/", "\\")
        if root in command_line and any(module in command_line for module in ("app.main", "app.jobs.worker", "app.jobs.beat")):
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
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("此启动脚本适用于 Windows。")
    python = BACKEND / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        raise SystemExit("缺少 backend/.venv，请先在 backend 目录运行 uv sync。")
    existing = existing_processes()
    if existing:
        print("检测到本项目已有后端进程，请先在原终端按 Ctrl+C 停止，避免旧 Worker 抢任务：")
        for process in existing:
            print(f"PID {process['ProcessId']} | {process['CommandLine']}")
        raise SystemExit(1)
    if args.check:
        check_beat_pid()
        print("环境检查通过：虚拟环境存在，未发现重复后端入口。未检查数据库、Redis 或 Milvus 连接。")
        return

    import msvcrt

    runtime = BACKEND / "runtime"
    runtime.mkdir(exist_ok=True)
    with (runtime / "backend-launcher.lock").open("a+b") as lock:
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
        logdir = runtime / "launcher-logs" / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
        logdir.mkdir(parents=True)
        environment = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
        children, threads, logs = [], [], []
        print(f"日志目录：{logdir}\n启动四个服务；按 Ctrl+C 全部停止。", flush=True)
        try:
            for name, arguments in SERVICES:
                logfile = (logdir / f"{name.lower()}.log").open("w", encoding="utf-8")
                logs.append(logfile)
                process = subprocess.Popen(
                    [str(python), "-X", "utf8", "-u", "-m", *arguments], cwd=BACKEND, env=environment,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                )
                children.append((name, process))
                thread = threading.Thread(target=relay, args=(name, process, logfile), daemon=True)
                threads.append(thread)
                thread.start()
            print("启动命令已发出，API 地址：http://127.0.0.1:8000；是否就绪请看各服务日志。", flush=True)
            while True:
                for name, process in children:
                    if process.poll() is not None:
                        raise SystemExit(f"{name} 已退出，退出码 {process.returncode}；其余服务将一起停止，请查看 {logdir}。")
                time.sleep(0.5)
        except KeyboardInterrupt:
            print("\n收到停止指令。", flush=True)
        finally:
            stop_children(children)
            for thread in threads:
                thread.join(timeout=3)
            for logfile in logs:
                logfile.close()


if __name__ == "__main__":
    main()
