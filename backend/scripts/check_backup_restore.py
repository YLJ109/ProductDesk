"""创建两套一次性容器验证真实迁移、检查点、数据库和文件恢复。"""

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
from time import perf_counter
from uuid import uuid4

from scripts.backup_restore import ROOT, Deployment, backup, restore


def current_corpus():
    """只读快照当前已发布父正文和不可变版本文件，不复制凭据或用户会话。"""
    from sqlalchemy import select, text

    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.modules.knowledge.models.document import Document
    from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
    from app.modules.knowledge.models.document_version import DocumentVersion

    with SessionLocal() as session, session.begin():
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        session.execute(text("SET LOCAL statement_timeout='10000ms'"))
        rows = session.execute(
            select(
                Document.id,
                DocumentVersion.id,
                DocumentVersion.object_key,
                DocumentVersion.parsed_object_key,
                DocumentParentChunk.id,
                DocumentParentChunk.content,
            )
            .join(DocumentVersion, Document.active_version_id == DocumentVersion.id)
            .join(DocumentParentChunk, DocumentParentChunk.version_id == DocumentVersion.id)
            .where(Document.deleted_at.is_(None), DocumentVersion.status == "published")
            .order_by(DocumentParentChunk.id)
        ).all()
    if not rows:
        raise ValueError("没有已发布资料可作真实规模恢复检查")
    records = [
        {"document_id": str(r[0]), "version_id": str(r[1]), "parent_id": str(r[4]), "content": r[5]} for r in rows
    ]
    root = get_settings().storage_root.resolve()
    files = {}
    for row in rows:
        for kind, key in (("original", row[2]), ("parsed", row[3])):
            if not key:
                continue
            target = (root / key).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                raise ValueError("当前资料文件缺失或路径不安全，拒绝伪造完整恢复证据")
            files[f"corpus/{row[1]}/{kind}"] = target
    byte_count = sum(p.stat().st_size for p in files.values())
    if byte_count > 512 * 1024 * 1024:
        raise ValueError("本次演练内存预算512MiB，需先改为流式导出再测试更大资料")
    payload = io.BytesIO()
    hashes = {}
    with tarfile.open(fileobj=payload, mode="w:gz") as archive:
        for name, path in files.items():
            value = path.read_bytes()
            hashes[name] = hashlib.sha256(value).hexdigest()
            member = tarfile.TarInfo(name)
            member.size = len(value)
            archive.addfile(member, io.BytesIO(value))
    return records, payload.getvalue(), hashes, byte_count


def main():
    """只删除本次随机命名项目的卷，不触碰已有部署。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-corpus", action="store_true", help="只读复制当前真实资料到隔离演练库")
    args = parser.parse_args()
    corpus = current_corpus() if args.current_corpus else None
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
        if corpus:
            import psycopg
            from psycopg.types.json import Jsonb

            records, archive, hashes, byte_count = corpus
            with psycopg.connect(
                host="127.0.0.1", port=port, dbname="productdesk", user="productdesk", password="isolated-recovery-only"
            ) as connection:
                connection.execute("CREATE TABLE recovery_corpus (data jsonb NOT NULL)")
                with connection.cursor() as cursor:
                    cursor.executemany("INSERT INTO recovery_corpus(data) VALUES (%s)", [(Jsonb(r),) for r in records])
            source.files("-xzf", "-", "-C", "/data/storage", stdin=archive)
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
        corpus_report = None
        if corpus:
            query = "SELECT md5(string_agg(data::text, '' ORDER BY data->>'parent_id')) FROM recovery_corpus"
            assert target.sql(query) == source.sql(query)
            restored_files = target.files("-czf", "-", "-C", "/data/storage", "corpus")
            checked = {}
            with tarfile.open(fileobj=io.BytesIO(restored_files), mode="r:gz") as archive:
                for member in archive:
                    if member.isfile():
                        checked[member.name] = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
            assert checked == hashes
            corpus_report = {
                "documents": len({r["document_id"] for r in records}),
                "parents": len(records),
                "files": len(hashes),
                "file_bytes": byte_count,
                "parent_utf8_bytes": sum(len(r["content"].encode()) for r in records),
                "database_digest_verified": True,
                "all_file_hashes_verified": True,
            }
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
            "scope": "PostgreSQL16 schema/checkpoint fixtures + optional corpus JSON snapshot/files; no Milvus/model/browser",
            "target_rto_seconds": 120,
            "target_rpo_records": 0,
            "actual_corpus": corpus_report,
        }
        assert report["restore_seconds"] < 120
        (output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        for deployment in (target, source):
            deployment.run("down", "--volumes", "--remove-orphans")


if __name__ == "__main__":
    main()
