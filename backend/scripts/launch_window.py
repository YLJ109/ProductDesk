"""Windows 启动窗口退出后，独立控制台仍能完成进程组和容器清理。"""

import _winapi
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

CONTAINERS = (
    "productdesk-milvus-standalone",
    "productdesk-milvus-minio",
    "productdesk-milvus-etcd",
    "productdesk-redis",
    "productdesk-postgres",
)


def follow():
    def open_reader(path, flags):
        return os.open(path, flags | os.O_TEMPORARY)

    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    args = [arg for arg in sys.argv[1:] if arg != "--window"]
    command = [sys.executable, "-X", "utf8", "-u", "-m", "scripts.start_backend", *args, "--owner", str(os.getpid())]
    print("正在检查依赖，关闭本窗口或按 Ctrl+C 可停止本次启动的服务。", flush=True)
    with tempfile.TemporaryFile() as log, open(log.name, "rb", opener=open_reader) as reader:
        child = subprocess.Popen(
            command,
            creationflags=subprocess.CREATE_NEW_CONSOLE,
            startupinfo=startup,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        try:
            while child.poll() is None:
                if data := reader.read():
                    print(data.decode("utf8", "replace"), end="", flush=True)
                time.sleep(0.2)
            print(reader.read().decode("utf8", "replace"), end="")
            return child.returncode
        except KeyboardInterrupt:
            return 0


def running():
    rows = subprocess.check_output(["docker", "ps", "--no-trunc", "--format", "{{.Names}} {{.ID}}"], text=True)
    return dict(row.split() for row in rows.splitlines() if row.strip())


@contextmanager
def manage(pid, infrastructure, force):
    handle = _winapi.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE

    def closed():
        return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_OBJECT_0

    owned = []
    try:
        if not force:
            try:
                infrastructure()
            except SystemExit as exc:
                if not str(exc).startswith("基础服务未就绪"):
                    raise
            else:
                yield closed
                return
        print("正在启动 ProductDesk 的 Docker 依赖…", flush=True)
        try:
            before = running()
        except (OSError, subprocess.CalledProcessError):
            raise SystemExit("请先启动 Docker Desktop，再运行 start.cmd。") from None
        try:
            infrastructure(docker=True)
        finally:
            after = running()
            owned = [after[name] for name in CONTAINERS if name in after and name not in before]
        yield closed
    finally:
        _winapi.CloseHandle(handle)
        if owned:
            subprocess.run(["docker", "stop", *owned], check=True)
