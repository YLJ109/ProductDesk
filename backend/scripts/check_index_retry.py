"""验证索引重新排队，使用真实数据库事务并回滚，不调用 Milvus 或模型。"""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.services import processing
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    if not hasattr(processing, "requeue_index_job"):
        raise SystemExit("请先保存本轮三个函数，再运行脚本")

    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                user = User(email=f"index-retry-{uuid4().hex}@example.com", status="active")
                session.add(user)
                session.flush()
                space = Workspace(name="索引重试测试", owner_id=user.id, status="active")
                session.add(space)
                session.flush()
                base = KnowledgeBase(workspace_id=space.id, name="测试资料", visibility="managers")
                session.add(base)
                session.flush()
                document = Document(
                    workspace_id=space.id,
                    knowledge_base_id=base.id,
                    filename="test.md",
                    content_hash="0" * 64,
                    size_bytes=10,
                )
                session.add(document)
                session.flush()
                version = DocumentVersion(
                    document_id=document.id, object_key="test/source", parsed_object_key="test/parsed", status="failed"
                )
                session.add(version)
                session.flush()
                parent = DocumentParentChunk(
                    version_id=version.id, parent_index=0, title="原父片段", content="待重新构建的正文"
                )
                task = Job(
                    workspace_id=space.id,
                    document_version_id=version.id,
                    type="index_document",
                    status="failed",
                    attempt=2,
                    progress=40,
                    error_code="index_failed",
                )
                session.add_all([parent, task])
                session.commit()

                def retry(attempt=2, workspace_id=None):
                    with Session(connection, join_transaction_mode="create_savepoint") as worker:
                        return processing.requeue_index_job(
                            worker, workspace_id=workspace_id or space.id, job_id=task.id, attempt=attempt
                        )

                assert not retry(attempt=1), "旧轮次不能重新排队"
                assert not retry(workspace_id=uuid4()), "不能跨空间重试"
                print("通过：旧轮次和跨空间请求被拒绝")

                for status in ("running", "queued", "succeeded"):
                    task.status = status
                    session.commit()
                    assert not retry(), "只有失败任务可以重新排队"
                task.status = "failed"
                session.commit()

                for case in ("published", "active", "missing_content", "deleted"):
                    version.status = "published" if case == "published" else "failed"
                    document.active_version_id = version.id if case == "active" else None
                    version.parsed_object_key = None if case == "missing_content" else "test/parsed"
                    if case == "deleted":
                        document.deleted_at = datetime.now(UTC)
                    session.commit()
                    try:
                        retry()
                    except RuntimeError:
                        pass
                    else:
                        raise AssertionError(f"无效版本不应重排：{case}")
                    session.refresh(task)
                    assert task.status == "failed", "版本重置失败时，任务重新排队必须回滚"
                    assert (
                        session.scalar(select(DocumentParentChunk.id).where(DocumentParentChunk.id == parent.id))
                        is not None
                    )
                    document.deleted_at = None
                    session.commit()
                print("通过：发布、生效、缺少正文、删除状态被拒绝，任务更新回滚")

                version.status = "failed"
                version.parsed_object_key = "test/parsed"
                document.active_version_id = None
                session.commit()
                assert retry()
                session.refresh(task)
                session.refresh(version)
                assert task.status == "queued" and task.attempt == 2 and task.progress == 0
                assert task.error_code is None and task.heartbeat_at is None
                assert version.status == "parsing" and version.parsed_object_key == "test/parsed"
                assert (
                    session.scalar(select(DocumentParentChunk.id).where(DocumentParentChunk.version_id == version.id))
                    is None
                )
                session.commit()
                assert not retry(), "重复请求不能再次重排"
                with Session(connection, join_transaction_mode="create_savepoint") as worker:
                    assert processing.start_index_job(worker, workspace_id=space.id, job_id=task.id) == 3
                print("通过：清理父片段、保留解析正文、重复请求拒绝、再次领取进入第三轮")
        finally:
            transaction.rollback()
            print("测试事务已回滚；本脚本不验证队列投递或 Milvus 清理")


if __name__ == "__main__":
    main()
