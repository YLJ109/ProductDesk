"""扫描Git候选源码中的明确凭据模式；仅报告路径/行号，不输出凭据。"""

import re
import subprocess
from pathlib import Path

PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{32,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def main():
    """未跟踪源码也在候选范围；本地环境/构建/运行产物依Git忽略规则排除。"""
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=root,
        capture_output=True,
        check=True,
    )
    findings = []
    for name in set(result.stdout.decode().split("\0")):
        file = root / name
        if (
            not name
            or not file.is_file()
            or file.suffix not in {".py", ".ts", ".vue", ".json", ".yaml", ".yml", ".toml", ".md"}
        ):
            continue
        for number, line in enumerate(file.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if any(pattern.search(line) for pattern in PATTERNS):
                findings.append(f"{name}:{number}")
    if findings:
        raise SystemExit("发现疑似凭据，需核实：\n" + "\n".join(sorted(findings)))
    print("源码凭据模式检查通过；不替代泄露响应或完整秘密扫描。")


if __name__ == "__main__":
    main()
