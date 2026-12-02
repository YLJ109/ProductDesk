"""补跑本次中文资料导入的排队/失败索引；不干预正在运行的任务。"""

import json

from sqlalchemy import select

from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.services.processing import requeue_index_job, run_index_job
from app.modules.rag.vector_store import create_index_store
from app.modules.workspaces.models.workspace import Workspace
from scripts.prepare_printer_corpus import ROOT, WORKSPACE
from scripts.seed_enterprise_support import OWNER_EMAIL


def main():
    """限定归属和文档名，通过原子领取及正常索引发布流程补跑一次。"""
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    filenames = [row["file"].split("/")[-1] for row in manifest]
    with SessionLocal() as session:
        uid = session.scalar(select(User.id).where(User.email == OWNER_EMAIL))
        wid = session.scalar(
            select(Workspace.id).where(
                Workspace.owner_id == uid, Workspace.name == WORKSPACE, Workspace.deleted_at.is_(None)
            )
        )
        assert wid
        jobs = session.execute(
            select(Job.id, Job.status, Job.attempt)
            .join(DocumentVersion, DocumentVersion.id == Job.document_version_id)
            .join(Document, Document.id == DocumentVersion.document_id)
            .where(
                Job.workspace_id == wid,
                Job.type == "index_document",
                Job.status.in_(["queued", "failed"]),
                Document.filename.in_(filenames),
                Document.deleted_at.is_(None),
            )
        ).all()
    store = create_index_store()
    failures = 0
    try:
        for jid, state, attempt in jobs:
            with SessionLocal() as session:
                if state == "failed" and not requeue_index_job(session, workspace_id=wid, job_id=jid, attempt=attempt):
                    continue
                try:
                    done = run_index_job(session, store, workspace_id=wid, job_id=jid)
                    print(f"索引 {'完成' if done else '已由其他执行者领取'}：{jid}", flush=True)
                except Exception as exc:
                    failures += 1
                    print(f"索引仍失败：{jid} / {type(exc).__name__}", flush=True)
    finally:
        store.client.close()
    if failures:
        raise SystemExit(f"本次补跑仍有 {failures} 项失败；未伪造发布状态。")


if __name__ == "__main__":
    main()
