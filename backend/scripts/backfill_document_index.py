"""为指定旧版本补建索引任务；默认只预览，--apply 才创建并投递。"""

import argparse
from uuid import UUID

from sqlalchemy import select, text

from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.knowledge.dispatch import enqueue_index_job
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.repositories.job import create_index_job


def prepare(version_id: UUID, apply: bool) -> tuple[UUID, UUID] | None:
    with SessionLocal() as session, session.begin():
        if not apply:
            session.execute(text("SET TRANSACTION READ ONLY"))
        document_id = select(DocumentVersion.document_id).where(DocumentVersion.id == version_id).scalar_subquery()
        statement = select(Document).where(Document.id == document_id, Document.deleted_at.is_(None))
        document = session.scalar(statement.with_for_update() if apply else statement)
        if document is None:
            raise ValueError("文档不存在或已删除")
        statement = select(DocumentVersion).where(DocumentVersion.id == version_id)
        version = session.scalar(statement.with_for_update() if apply else statement)
        if version is None:
            raise ValueError("版本不存在")
        print(f"文档：{document.filename}\n版本：{version.id}\n状态：{version.status}")
        if document.active_version_id is not None:
            print("跳过：文档已有生效版本，本脚本不会替换它。")
            return None
        if version.status != "parsing" or not version.parsed_object_key:
            print("跳过：仅补建已有解析正文、仍为 parsing 的旧版本。")
            return None
        jobs = session.scalars(select(Job).where(Job.document_version_id == version_id)).all()
        parsed = any(job.type == "parse_document" and job.status == "succeeded" for job in jobs)
        if not parsed:
            raise ValueError("解析任务尚未成功，不能补建索引")
        index = next((job for job in jobs if job.type == "index_document"), None)
        if index is not None and index.status != "queued":
            print(f"跳过：已有索引任务，状态为 {index.status}。")
            return None
        if not apply:
            print("预览：将补建并投递索引任务。" if index is None else "预览：将重新投递已有排队任务。")
            print("复用解析正文，不调用 MinerU；Worker 将调用配置的 Embedding 并写入 Milvus。")
            return None
        if index is None:
            index = create_index_job(session, workspace_id=document.workspace_id, document_version_id=version_id)
        return document.workspace_id, index.id  # 离开事务并提交成功后，调用方才投递


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version-id", required=True, type=UUID)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    target = prepare(args.version_id, args.apply)
    if target is None:
        return
    workspace_id, job_id = target
    try:
        enqueue_index_job(workspace_id=workspace_id, job_id=job_id)
    except Exception:
        raise SystemExit(f"任务 {job_id} 已保存，但投递失败。检查 Redis 后重跑同一命令，不会重复建任务。") from None
    print(f"已投递索引任务：{job_id}；请观察 Worker，投递成功不代表索引完成。")


if __name__ == "__main__":
    main()
