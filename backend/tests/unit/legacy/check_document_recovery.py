"""文档补投、索引失效与向量幂等回归；默认不连接外部服务。"""

import argparse
import unittest
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from langchain_core.documents import Document

from app.jobs import maintenance
from app.modules.knowledge.services import processing
from app.modules.rag import vector_store
from app.modules.rag.chunker import split_parent_child_document
from app.modules.rag.parser import parse_text


class RecoveryTests(unittest.TestCase):
    def test_index_dispatch_uses_index_queue_after_commit(self):
        job = SimpleNamespace(id=uuid4(), workspace_id=uuid4())
        events = []
        with (
            patch.object(maintenance, "SessionLocal") as factory,
            patch.object(maintenance, "list_index_jobs", return_value=[job]),
            patch.object(maintenance, "reserve_parse_job_dispatch", return_value=True) as reserve,
            patch("app.modules.knowledge.dispatch.enqueue_index_job") as enqueue,
        ):
            factory.return_value.__exit__.side_effect = lambda *args: events.append("closed")
            enqueue.side_effect = lambda **kwargs: self.assertGreaterEqual(len(events), 2)
            self.assertEqual(maintenance.redispatch_document_jobs(job_type="index_document"), (1, 1, 0))
            self.assertEqual(reserve.call_args.kwargs["job_type"], "index_document")

    def test_index_dispatch_failure_is_counted(self):
        job = SimpleNamespace(id=uuid4(), workspace_id=uuid4())
        with (
            patch.object(maintenance, "SessionLocal"),
            patch.object(maintenance, "list_index_jobs", return_value=[job]),
            patch.object(maintenance, "reserve_parse_job_dispatch", return_value=True),
            patch("app.modules.knowledge.dispatch.enqueue_index_job", side_effect=ConnectionError("queue")),
            self.assertLogs(maintenance.logger, level="ERROR"),
        ):
            self.assertEqual(maintenance.redispatch_document_jobs(job_type="index_document"), (1, 0, 1))

    def test_index_expiry_does_not_expire_parse_job(self):
        job = SimpleNamespace(id=uuid4(), workspace_id=uuid4(), attempt=2)
        with (
            patch.object(maintenance, "SessionLocal"),
            patch.object(maintenance, "list_index_jobs", return_value=[job]) as query,
            patch.object(maintenance, "expire_index_job", return_value=True) as expire,
            patch.object(maintenance, "expire_parse_job") as parse,
        ):
            self.assertEqual(maintenance.expire_document_jobs(job_type="index_document"), (1, 1, 0, 0))
            self.assertEqual(query.call_args.kwargs["status"], "running")
            self.assertEqual(expire.call_args.kwargs["attempt"], 2)
            parse.assert_not_called()

    def test_stale_index_marks_version_failed_but_recovered_heartbeat_does_not(self):
        now = datetime.now(UTC)
        job = SimpleNamespace(document_version_id=uuid4(), heartbeat_at=now - timedelta(hours=2), status="running")
        version = SimpleNamespace(status="embedding")
        with (
            patch.object(processing.job_repository, "lock_running_index_job", return_value=job) as lock,
            patch.object(processing.document_repository, "get_document_version", return_value=version),
        ):
            scope = dict(workspace_id=uuid4(), job_id=uuid4(), attempt=2, cutoff=now - timedelta(hours=1))
            self.assertTrue(processing.expire_index_job(MagicMock(), **scope))
            self.assertEqual((job.status, job.error_code, version.status), ("failed", "index_timeout", "failed"))
            job.heartbeat_at = now
            version.status = "embedding"
            self.assertFalse(processing.expire_index_job(MagicMock(), **scope))
            self.assertEqual(version.status, "embedding")
            lock.return_value = None
            self.assertFalse(processing.expire_index_job(MagicMock(), **scope))

    def test_same_version_rebuild_keeps_parent_ids(self):
        content = parse_text("# 测试\n## 上传\n选择文件并上传。".encode())
        options = dict(
            content_format="markdown", parent_chunk_size=100, chunk_size=20, chunk_overlap=2, version_id=uuid4()
        )
        first, children = split_parent_child_document(content, **options)
        second, _ = split_parent_child_document(content, **options)
        self.assertEqual([doc.metadata["parent_id"] for doc in first], [doc.metadata["parent_id"] for doc in second])
        self.assertTrue(all(doc.metadata["parent_id"] == first[0].metadata["parent_id"] for doc in children))

    def test_vector_retry_uses_upsert_with_same_ids(self):
        store = MagicMock(col=None)
        scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), document_id=uuid4(), version_id=uuid4())
        chunks = [Document(page_content="上传说明", metadata={"chunk_index": 0})]
        first = vector_store.add_document_chunks(store, chunks, **scope)
        store.col = object()
        second = vector_store.add_document_chunks(store, chunks, **scope)
        self.assertEqual(first, second)
        self.assertEqual(store.upsert.call_args.kwargs["ids"], first)
        store.add_documents.assert_called_once()

    def test_vector_filter_excludes_orphan_parents(self):
        store = MagicMock()
        parent_id = uuid4()
        vector_store.search_document_chunks(
            store,
            workspace_id=uuid4(),
            knowledge_base_id=uuid4(),
            version_ids=[uuid4()],
            parent_ids=[parent_id],
            query="上传",
            top_k=5,
        )
        self.assertIn(f'parent_id in ["{parent_id}"]', store.similarity_search.call_args.kwargs["expr"])


def live_vector_check():
    """只在本机创建独立集合，固定假向量，不调用云端。"""
    from langchain_core.embeddings import DeterministicFakeEmbedding

    name = "test_rewrite_" + uuid4().hex
    store = vector_store.create_vector_store(DeterministicFakeEmbedding(size=8), name)
    try:
        scope = dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), document_id=uuid4(), version_id=uuid4())
        chunks = [Document(page_content="知识库上传说明", metadata={"chunk_index": 0, "parent_id": str(uuid4())})]
        first = vector_store.add_document_chunks(store, chunks, **scope)
        second = vector_store.add_document_chunks(store, chunks, **scope)
        assert first == second
        result = store.client.query(collection_name=name, filter=f'pk == "{first[0]}"', output_fields=["count(*)"])
        assert result[0]["count(*)"] == 1, result
        print("通过：真实 Milvus 首次写入→重复 upsert，主键记录只有一条；未调用云端向量")
    finally:
        try:
            store.client.drop_collection(collection_name=name)
        finally:
            store.client.close()


def database_check():
    """真实 SQL 验证补投与租约失效，保存点回滚，队列出口模拟。"""
    from sqlalchemy.orm import Session

    from app.db import model_registry  # noqa: F401
    from app.db.session import engine
    from app.modules.auth.models.user import User
    from app.modules.knowledge.models.document import Document as StoredDocument
    from app.modules.knowledge.models.document_version import DocumentVersion
    from app.modules.knowledge.models.job import Job
    from app.modules.knowledge.models.knowledge_base import KnowledgeBase
    from app.modules.workspaces.models.workspace import Workspace

    user_id, workspace_id, base_id, document_id = [uuid4() for _ in range(4)]
    job_ids = {key: uuid4() for key in ("queued", "stale", "fresh", "parse")}
    version_ids = {key: uuid4() for key in job_ids}
    old = datetime.now(UTC) - timedelta(hours=2)
    with engine.connect() as connection:
        outer = connection.begin()

        def session_factory():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        try:
            with session_factory() as session, session.begin():
                session.add(User(id=user_id, email=f"recovery-{user_id.hex}@example.com"))
                session.flush()
                session.add(Workspace(id=workspace_id, name="索引恢复测试", owner_id=user_id))
                session.flush()
                session.add(
                    KnowledgeBase(id=base_id, workspace_id=workspace_id, name="恢复测试", visibility="workspace")
                )
                session.flush()
                session.add(
                    StoredDocument(
                        id=document_id,
                        workspace_id=workspace_id,
                        knowledge_base_id=base_id,
                        filename="recovery.txt",
                        content_hash="a" * 64,
                        size_bytes=1,
                    )
                )
                session.flush()
                for name in job_ids:
                    parsed = name != "parse"
                    session.add(
                        DocumentVersion(
                            id=version_ids[name],
                            document_id=document_id,
                            object_key="test/source",
                            parsed_object_key="test/parsed" if parsed else None,
                            status="parsing" if name in ("queued", "parse") else "embedding",
                        )
                    )
                    session.flush()
                    session.add(
                        Job(
                            id=job_ids[name],
                            workspace_id=workspace_id,
                            document_version_id=version_ids[name],
                            type="parse_document" if name == "parse" else "index_document",
                            attempt=1,
                            status="queued" if name == "queued" else "running",
                            created_at=old,
                            updated_at=old,
                            heartbeat_at=datetime.now(UTC) if name == "fresh" else old,
                        )
                    )

            with patch.object(maintenance, "SessionLocal", side_effect=session_factory):
                with patch("app.modules.knowledge.dispatch.enqueue_index_job") as enqueue:
                    assert maintenance.redispatch_document_jobs(job_type="index_document") == (1, 1, 0)
                    assert enqueue.call_args.kwargs["job_id"] == job_ids["queued"]
                assert maintenance.expire_document_jobs(job_type="index_document", timeout_seconds=3600) == (1, 1, 0, 0)

            with session_factory() as session:
                assert not processing.complete_index_job(
                    session, workspace_id=workspace_id, job_id=job_ids["stale"], attempt=1
                )
                assert processing.requeue_index_job(
                    session, workspace_id=workspace_id, job_id=job_ids["stale"], attempt=1
                )
                assert processing.start_index_job(session, workspace_id=workspace_id, job_id=job_ids["stale"]) == 2
                assert not processing.fail_index_job(
                    session, workspace_id=workspace_id, job_id=job_ids["stale"], attempt=1
                )
                with session.begin():
                    assert session.get(Job, job_ids["fresh"]).status == "running"
                    assert session.get(Job, job_ids["parse"]).status == "running"
            print("通过：真实 SQL 索引补投、过期收尾、重试轮次和迟到完成保护；队列出口模拟")
        finally:
            outer.rollback()
            print("数据库恢复测试已回滚")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="额外检查本机 Milvus 独立测试集合")
    parser.add_argument("--database", action="store_true", help="额外执行真实 PostgreSQL 恢复测试，数据回滚")
    args = parser.parse_args()
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(RecoveryTests))
    if not result.wasSuccessful():
        raise SystemExit(1)
    if args.live:
        live_vector_check()
    if args.database:
        database_check()


if __name__ == "__main__":
    main()
