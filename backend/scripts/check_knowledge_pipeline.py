"""知识库链路验收：真实 PostgreSQL 与临时文件；--live 使用真实向量模型和临时 Milvus 集合。"""

import argparse
import json
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from langchain_core.documents import Document as TextDocument
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import model_registry  # noqa: F401
from app.db.session import engine
from app.integrations import storage
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.repositories.job import get_queued_index_job_id
from app.modules.knowledge.services.processing import run_index_job, run_parse_job
from app.modules.knowledge.services.retrieval import search_parent_chunks
from app.modules.rag.vector_store import add_document_chunks
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace

SOURCE = """## E104 故障处理
### 原因
电源连接异常。
### 处理步骤
先断电，再检查接线。
### 注意事项
禁止带电拆卸。

## E105 温度异常
检查通风，等待降温。
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="真实调用已配置的向量模型和 Milvus，可能产生模型费用")
    args = parser.parse_args()
    settings = get_settings()
    collection_name = f"test_knowledge_pipeline_{uuid4().hex}"
    store = None

    with ExitStack() as stack:
        root = Path(stack.enter_context(TemporaryDirectory(prefix="productdesk-pipeline-")))
        stack.enter_context(
            patch.object(
                storage,
                "get_settings",
                return_value=SimpleNamespace(
                    storage_root=root,
                    max_upload_bytes=settings.max_upload_bytes,
                    max_parsed_bytes=settings.max_parsed_bytes,
                ),
            )
        )
        connection = stack.enter_context(engine.connect())
        transaction = connection.begin()

        def new_session():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        try:
            stored = storage.save_upload(BytesIO(SOURCE.encode("utf-8")))
            with new_session() as session, session.begin():
                user = User(email=f"pipeline-{uuid4().hex}@example.com", status="active")
                session.add(user)
                session.flush()
                space = Workspace(name="链路验收", owner_id=user.id, status="active")
                session.add(space)
                session.flush()
                session.add(Membership(workspace_id=space.id, user_id=user.id, role="owner", status="active"))
                base = KnowledgeBase(workspace_id=space.id, name="临时手册", visibility="managers")
                session.add(base)
                session.flush()
                document = Document(
                    workspace_id=space.id,
                    knowledge_base_id=base.id,
                    filename="test.md",
                    content_hash=stored.content_hash,
                    size_bytes=stored.size_bytes,
                )
                session.add(document)
                session.flush()
                old_version = DocumentVersion(document_id=document.id, object_key="test/old", status="published")
                version = DocumentVersion(document_id=document.id, object_key=stored.object_key)
                session.add_all([old_version, version])
                session.flush()
                old_parent = DocumentParentChunk(
                    version_id=old_version.id, parent_index=0, title="旧手册", content="旧版故障处理"
                )
                session.add(old_parent)
                document.active_version_id = old_version.id
                parse_job = Job(workspace_id=space.id, document_version_id=version.id, type="parse_document")
                session.add(parse_job)
                session.flush()
                wid, bid, uid, did, vid, pid = space.id, base.id, user.id, document.id, version.id, parse_job.id
                old_vid, old_parent_id = old_version.id, old_parent.id

            with new_session() as session:
                assert run_parse_job(session, workspace_id=wid, job_id=pid), "文本解析应成功"
                index_id = get_queued_index_job_id(session, workspace_id=wid, parse_job_id=pid)
                assert index_id is not None, "解析完成应自动创建索引任务"
            print("通过：真实文本解析、正文文件保存、自动创建索引任务")

            if args.live:
                from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings
                from app.modules.rag.vector_store import create_vector_store

                print(f"真实模式使用临时集合：{collection_name}", flush=True)
                embeddings = (
                    create_bailian_embeddings()
                    if settings.embedding_provider == "bailian"
                    else create_ollama_embeddings()
                )
                store = create_vector_store(embeddings, collection_name)
            else:
                indexed = []
                store = MagicMock()
                store.col = None

                def add(documents, ids, **kwargs):
                    indexed.extend(doc.model_copy(deep=True) for doc in documents)
                    return ids

                def search(query, **kwargs):
                    expr = kwargs["expr"]
                    assert f'workspace_id == "{wid}"' in expr and f'knowledge_base_id == "{bid}"' in expr
                    allowed = json.JSONDecoder().raw_decode(expr.split("version_id in ", 1)[1])[0]
                    assert allowed == [str(vid)], "检索范围只能包含新生效版本"
                    return [doc for doc in reversed(indexed) if doc.metadata["version_id"] in allowed][: kwargs["k"]]

                store.add_documents.side_effect = add
                store.similarity_search.side_effect = search

            with new_session() as session:
                assert run_index_job(session, store, workspace_id=wid, job_id=index_id), "索引流程应成功"
                assert not session.in_transaction(), "写入和发布完成后应结束数据库事务"
                assert not run_index_job(session, store, workspace_id=wid, job_id=index_id), "重复消息不能重新写入"
            with new_session() as session:
                task, result, current = (
                    session.get(Job, index_id),
                    session.get(DocumentVersion, vid),
                    session.get(Document, did),
                )
                assert task.status == "succeeded" and task.progress == 100
                assert result.status == "published" and current.active_version_id == vid
                parents = list(
                    session.scalars(select(DocumentParentChunk).where(DocumentParentChunk.version_id == vid))
                )
                assert parents, "完整索引必须保存父正文"
                if not args.live:
                    assert store.add_documents.call_count == 1, "重复消息不能重复入库"
            print("通过：完整索引、自动发布、生效版本切换、重复执行跳过")

            historical = TextDocument(
                page_content="E104 故障处理：先断电，再检查接线。", metadata={"parent_id": str(old_parent_id)}
            )
            add_document_chunks(
                store, [historical], workspace_id=wid, knowledge_base_id=bid, document_id=did, version_id=old_vid
            )
            with new_session() as session:
                found = search_parent_chunks(
                    session,
                    store,
                    workspace_id=wid,
                    knowledge_base_id=bid,
                    user_id=uid,
                    query="E104 检查接线",
                    top_k=10,
                )
                assert found and all(row.version_id == vid for row in found), "不能返回旧版本父正文"
                assert any("先断电" in row.content and "禁止带电拆卸" in row.content for row in found), (
                    "父正文应包含步骤与注意事项"
                )
            print("通过：历史子片段被过滤，返回新版本完整父正文")
        finally:
            transaction.rollback()
            print("数据库测试事务已回滚")
            if args.live and store is not None:
                try:
                    store.client.drop_collection(collection_name=collection_name)
                    print("临时 Milvus 集合已删除")
                finally:
                    store.client.close()
    print("验收结束：临时文件已清理；本脚本未验证 HTTP 上传和真实队列消费。")


if __name__ == "__main__":
    main()
