"""前后端规范与 pytest 离线回归；不访问真实数据库、队列或模型。"""

import shutil
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"


def main() -> None:
    """只检查，不自动格式化；任一检查失败立即返回失败状态。"""
    pnpm = shutil.which("pnpm.cmd" if sys.platform == "win32" else "pnpm")
    if not pnpm:
        raise SystemExit("未找到 pnpm，请先安装项目要求的前端包管理器。")
    steps = [
        (
            "Python 静态检查",
            [sys.executable, "-m", "ruff", "check", "app", "scripts", "tests", "migrations", "conftest.py"],
            BACKEND,
        ),
        (
            "Python 格式检查",
            [sys.executable, "-m", "ruff", "format", "--check", "app", "scripts", "tests", "migrations", "conftest.py"],
            BACKEND,
        ),
        ("前端格式检查", [pnpm, "format:check"], FRONTEND),
        ("前端行为回归", [pnpm, "test"], FRONTEND),
        ("前端类型与构建", [pnpm, "build"], FRONTEND),
    ]
    steps.append(("pytest 离线回归", [sys.executable, "-X", "utf8", "-m", "pytest", "-q"], BACKEND))
    for index, (label, command, directory) in enumerate(steps, 1):
        print(f"[{index}/{len(steps)}] {label}", flush=True)
        subprocess.run(command, cwd=directory, check=True, timeout=120)
    print("通过：规范、类型、构建与 pytest 离线回归。真实页面确认建单需单独验收。")


if __name__ == "__main__":
    main()
