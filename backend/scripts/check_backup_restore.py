"""创建两套一次性容器验证真实迁移、检查点、数据库和文件恢复。"""

import json
import os
import subprocess
import sys
from time import perf_counter
from uuid import uuid4

from scripts.backup_restore import ROOT, Deployment, backup, restore


def main():
    """只删除本次随机命名项目的卷，不触碰已有部署。"""
    suffix = uuid4().hex[:12]
    compose = ROOT / "deploy/recovery/compose.yaml"
    source = Deployment(f"pd-recovery-source-{suffix}", compose, file_service="files")
    target = Deployment(f"pd-recovery-target-{suffix}", compose, file_service="files")
    output = ROOT / "backend/test-artifacts/recovery" / suffix
    output.mkdir(parents=True)
    started = perf_counter()
    try:
        source.run("up", "-d", "--wait", "postgres")
        port = source.run("port", "postgres", "5432").decode().strip().rsplit(":", 1)[1]
        environment = dict(
            os.environ,
            DB_HOST="127.0.0.1",
            DB_PORT=port,
            DB_NAME="productdesk",
            DB_USER="productdesk",
            DB_PASSWORD="isolated-recovery-only",
        )
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=ROOT / "backend",
            env=environment,
            check=True,
            timeout=90,
        )
        subprocess.run(
            [sys.executable, "-m", "scripts.setup_agent_checkpoints"],
            cwd=ROOT / "backend",
            env=environment,
            check=True,
            timeout=60,
        )
        source.sql(
            "INSERT INTO workspace_audit_logs(id, workspace_id, actor_id, target_id, action, changes) "
            f"VALUES ('{uuid4()}', '{uuid4()}', '{uuid4()}', '{uuid4()}', 'recovery.fixture', '{{}}')"
        )
        # 在真实检查点 schema 增加演练标记，验证非 public schema 一并备份。
        source.sql(
            "CREATE TABLE agent_checkpoints.recovery_probe(value text); "
            "INSERT INTO agent_checkpoints.recovery_probe VALUES ('checkpoint-restored')"
        )
        source.run(
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--entrypoint",
            "sh",
            "files",
            "-ec",
            "mkdir -p /data/storage/original /data/storage/parsed; "
            "printf 'original-document' > /data/storage/original/probe.txt; "
            "printf 'parsed-document' > /data/storage/parsed/probe.md",
        )
        snapshot = perf_counter()
        backup(source, output / "snapshot")
        backup_seconds = perf_counter() - snapshot
        recovery = perf_counter()
        target.run("up", "-d", "--wait", "postgres")
        restore(target, output / "snapshot")
        assert target.sql("SELECT count(*) FROM workspace_audit_logs WHERE action='recovery.fixture'") == "1"
        assert target.sql("SELECT value FROM agent_checkpoints.recovery_probe") == "checkpoint-restored"
        assert target.sql("SELECT count(*) FROM agent_checkpoints.checkpoint_migrations") == source.sql(
            "SELECT count(*) FROM agent_checkpoints.checkpoint_migrations"
        )
        actual = target.run(
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--entrypoint",
            "cat",
            "files",
            "/data/storage/original/probe.txt",
            "/data/storage/parsed/probe.md",
        )
        assert actual == b"original-documentparsed-document"
        try:
            restore(target, output / "snapshot")
        except ValueError as exc:
            assert "空库" in str(exc)
        else:
            raise AssertionError("非空目标没有被拒绝")
        report = {
            "backup_seconds": round(backup_seconds, 3),
            "restore_seconds": round(perf_counter() - recovery, 3),
            "total_seconds": round(perf_counter() - started, 3),
            "lost_committed_fixture_records": 0,
            "scope": "PostgreSQL16 full schema + checkpoints + two files; no Milvus/model/browser",
            "target_rto_seconds": 120,
            "target_rpo_records": 0,
        }
        assert report["restore_seconds"] < 120
        (output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        for deployment in (target, source):
            deployment.run("down", "--volumes", "--remove-orphans")


if __name__ == "__main__":
    main()
