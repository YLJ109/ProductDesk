"""验证父片段入库；--live 联合验证真实 Milvus 和向量模型，测试记录回滚。"""

import argparse
from datetime import UTC, datetime
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.rag.chunker import split_parent_child_document
from app.modules.rag.schemas import ParsedBlock, ParsedDocument
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def check_live_search(
    connection, *, workspace_id, knowledge_base_id, user_id, document_id, version_id, parents, children
):
    from app.core.config import get_settings
    from app.modules.knowledge.services.retrieval import search_parent_chunks
    from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings
    from app.modules.rag.vector_store import add_document_chunks, create_vector_store

    settings = get_settings()
    embeddings = create_bailian_embeddings() if settings.embedding_provider == "bailian" else create_ollama_embeddings()
    name = f"test_parent_search_{uuid4().hex}"
    store = create_vector_store(embeddings, name)
    try:
        add_document_chunks(
            store,
            children,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            document_id=document_id,
            version_id=version_id,
        )
        # 测试复用同一连接以读取未提交的临时数据，最外层事务最后回滚。
        with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as search_session:
            found = search_parent_chunks(
                search_session,
                store,
                workspace_id=workspace_id,
                knowledge_base_id=knowledge_base_id,
                user_id=user_id,
                query="选择文件并上传",
                top_k=5,
            )
            expected = {UUID(parent.metadata["parent_id"]): parent.page_content for parent in parents}
            assert found, "真实混合检索没有返回父正文"
            assert len({row.id for row in found}) == len(found), "父正文没有去重"
            assert all(row.id in expected and row.content == expected[row.id] for row in found), "父正文或关联错误"
            assert any(len(row.content) > 100 for row in found), "未验证到小片段取回更大正文"
            print("通过：真实子片段混合检索 → 父编号 → PostgreSQL 完整父正文")
            print("父正文预览：", found[0].content[:160])
    finally:
        try:
            store.client.drop_collection(collection_name=name)
        except Exception as exc:
            print(f"测试集合清理失败，请检查集合 {name}：{exc}")


def main() -> None:
    from app.modules.knowledge.repositories.document import save_parent_chunks

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval", action="store_true", help="同时检查父正文回查")
    parser.add_argument("--live", action="store_true", help="真实调用向量模型和 Milvus，再回查父正文")
    parser.add_argument("--publish", action="store_true", help="检查版本发布条件和生效指针")
    parser.add_argument("--index-job", action="store_true", help="检查索引任务创建和重复约束")
    parser.add_argument("--claim-index", action="store_true", help="同时检查索引任务领取；包含任务创建检查")
    parser.add_argument("--start-index", action="store_true", help="检查领取任务与切分状态的事务一致性")
    parser.add_argument("--save-index", action="store_true", help="检查父片段保存与向量化状态的事务一致性")
    parser.add_argument("--complete-index", action="store_true", help="检查索引完成、发布和事务回滚，不调用模型")
    args = parser.parse_args()
    if args.save_index and (args.index_job or args.claim_index or args.start_index):
        parser.error("--save-index 请与任务创建、领取、启动检查分开运行")
    if args.complete_index and any(
        (args.save_index, args.index_job, args.claim_index, args.start_index, args.publish, args.retrieval, args.live)
    ):
        parser.error("--complete-index 请单独运行")
    text = "# 上传\n" + "选择文件并上传，等待解析完成后可以预览正文。" * 12 + "\n\n# 重试\n点击重试。"
    parsed = ParsedDocument(parser_version="test", blocks=[ParsedBlock(text=text)])
    parents, children = split_parent_child_document(
        parsed, content_format="markdown", parent_chunk_size=500, chunk_size=100, chunk_overlap=10
    )
    parent_ids = [UUID(parent.metadata["parent_id"]) for parent in parents]
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(connection, join_transaction_mode="create_savepoint") as session, session.begin():
                user = User(email=f"parent-{uuid4().hex}@example.com", status="active")
                session.add(user)
                session.flush()
                space = Workspace(name="父片段测试", owner_id=user.id, status="active")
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
                    size_bytes=100,
                )
                session.add(document)
                session.flush()
                version = DocumentVersion(document_id=document.id, object_key="test/parent-source")
                session.add(version)
                session.flush()
                if args.save_index:
                    from app.modules.knowledge.models.job import Job
                    from app.modules.knowledge.services.processing import save_index_parents

                    version.status = "chunking"
                    task = Job(
                        workspace_id=space.id,
                        document_version_id=version.id,
                        type="index_document",
                        status="running",
                        attempt=1,
                    )
                    session.add(task)
                    session.flush()
                    wid, jid = space.id, task.id

                    def save(items, attempt=1):
                        with Session(
                            connection, join_transaction_mode="create_savepoint", expire_on_commit=False
                        ) as worker:
                            return save_index_parents(
                                worker, workspace_id=wid, job_id=jid, attempt=attempt, parents=items
                            )

                    assert not save(parents, attempt=2), "旧轮次不能保存父片段"
                    try:
                        save([parents[0], parents[0]])
                    except IntegrityError:
                        pass
                    else:
                        raise AssertionError("重复父编号应导致保存失败")
                    session.refresh(version)
                    assert version.status == "chunking", "保存失败不应进入向量化状态"
                    assert (
                        session.scalar(
                            select(DocumentParentChunk.id).where(DocumentParentChunk.version_id == version.id)
                        )
                        is None
                    )
                    assert save(parents), "当前轮次应保存成功"
                    session.refresh(version)
                    assert version.status == "embedding", "父片段保存后应进入向量化状态"
                    assert not save(parents), "已进入向量化的版本不能重复保存父片段"
                    print("通过：执行轮次保护、父片段原子保存、失败回滚和向量化状态切换")
                else:
                    save_parent_chunks(session, version_id=version.id, parents=parents)
                if args.complete_index:
                    from app.modules.knowledge.models.job import Job
                    from app.modules.knowledge.repositories import document as repository
                    from app.modules.knowledge.services.processing import complete_index_job

                    old_version = DocumentVersion(document_id=document.id, object_key="test/old", status="published")
                    session.add(old_version)
                    session.flush()
                    document.active_version_id = old_version.id
                    version.status = "embedding"
                    task = Job(
                        workspace_id=space.id,
                        document_version_id=version.id,
                        type="index_document",
                        status="running",
                        attempt=1,
                    )
                    session.add(task)
                    session.flush()
                    wid, jid = space.id, task.id

                    def complete(attempt=1, scope=wid):
                        with Session(connection, join_transaction_mode="create_savepoint") as worker:
                            return complete_index_job(worker, workspace_id=scope, job_id=jid, attempt=attempt)

                    assert not complete(attempt=2), "错误轮次不能发布"
                    assert not complete(scope=uuid4()), "跨空间不能发布"
                    original_publish = repository.publish_document_version

                    def publish_then_fail(*args, **kwargs):
                        assert original_publish(*args, **kwargs), "应先完成事务内发布"
                        raise RuntimeError("模拟发布后、提交前异常")

                    with patch.object(repository, "publish_document_version", side_effect=publish_then_fail):
                        try:
                            complete()
                        except RuntimeError:
                            pass
                        else:
                            raise AssertionError("模拟异常必须向外传播")
                    session.refresh(document)
                    session.refresh(version)
                    session.refresh(task)
                    assert document.active_version_id == old_version.id, "失败应保留旧生效版本"
                    assert version.status == "embedding" and task.status == "running", "发布与任务状态必须一起回滚"
                    assert complete(), "当前轮次应完成并发布"
                    session.refresh(document)
                    session.refresh(version)
                    session.refresh(task)
                    assert document.active_version_id == version.id and version.status == "published"
                    assert task.status == "succeeded" and task.progress == 100
                    assert not complete(), "重复完成不能再次发布"
                    found = repository.get_parent_chunks(
                        session, workspace_id=wid, knowledge_base_id=base.id, parent_ids=parent_ids
                    )
                    assert len(found) == len(parents), "完成后父正文应可被检索返回"
                    print("通过：索引完成与发布原子提交、失败保留旧版本、轮次与空间隔离、父正文可读取")
                if args.index_job or args.claim_index or args.start_index:
                    from app.modules.knowledge.repositories.job import create_index_job, create_parse_job

                    index_job = create_index_job(session, workspace_id=space.id, document_version_id=version.id)
                    parse_job = create_parse_job(session, workspace_id=space.id, document_version_id=version.id)
                    session.refresh(index_job)
                    assert index_job.id != parse_job.id, "解析与索引应为不同任务"
                    assert index_job.type == "index_document" and index_job.status == "queued"
                    assert index_job.workspace_id == space.id and index_job.document_version_id == version.id
                    assert index_job.attempt == 0 and index_job.progress == 0
                    try:
                        with session.begin_nested():
                            create_index_job(session, workspace_id=space.id, document_version_id=version.id)
                    except IntegrityError:
                        pass
                    else:
                        raise AssertionError("同版本不能重复创建索引任务")
                    print("通过：索引任务默认值正确，可与解析任务共存，同版本重复索引任务被拒绝")
                    if args.start_index:
                        from app.modules.knowledge.services.processing import start_index_job

                        wid, jid = space.id, index_job.id
                        with Session(
                            connection, join_transaction_mode="create_savepoint", expire_on_commit=False
                        ) as worker:
                            try:
                                start_index_job(worker, workspace_id=wid, job_id=jid)
                            except RuntimeError:
                                pass
                            else:
                                raise AssertionError("没有解析产物时不能开始索引")
                        session.refresh(index_job)
                        assert index_job.status == "queued" and index_job.attempt == 0, "启动失败应回滚任务领取"
                        version.status = "parsing"
                        version.parsed_object_key = "parsed/test/result.json"
                        version.parser_version = "test"
                        session.flush()
                        with Session(
                            connection, join_transaction_mode="create_savepoint", expire_on_commit=False
                        ) as worker:
                            assert start_index_job(worker, workspace_id=wid, job_id=jid) == 1
                            assert start_index_job(worker, workspace_id=wid, job_id=jid) is None
                        session.refresh(index_job)
                        session.refresh(version)
                        assert index_job.status == "running" and version.status == "chunking"
                        print("通过：索引启动原子更新任务和版本，失败回滚，重复启动被拒绝")
                        # 恢复临时记录，允许同时执行后续领取专项检查。
                        index_job.status = "queued"
                        index_job.attempt = 0
                        session.flush()
                    if args.claim_index:
                        from app.modules.knowledge.repositories.job import claim_index_job

                        assert claim_index_job(session, workspace_id=uuid4(), job_id=index_job.id) is None
                        assert claim_index_job(session, workspace_id=space.id, job_id=parse_job.id) is None
                        assert claim_index_job(session, workspace_id=space.id, job_id=uuid4()) is None
                        claimed = claim_index_job(session, workspace_id=space.id, job_id=index_job.id)
                        assert claimed is not None and claimed.status == "running" and claimed.attempt == 1
                        assert claimed.progress == 0 and claimed.error_code is None and claimed.heartbeat_at is not None
                        assert claim_index_job(session, workspace_id=space.id, job_id=index_job.id) is None
                        for state in ("failed", "succeeded"):
                            index_job.status = state
                            session.flush()
                            assert claim_index_job(session, workspace_id=space.id, job_id=index_job.id) is None
                        print("通过：索引任务领取、类型与空间隔离、心跳初始化、重复和结束状态拒绝")
                session.expire_all()
                rows = list(
                    session.scalars(select(DocumentParentChunk).where(DocumentParentChunk.version_id == version.id))
                )
                assert {row.id for row in rows} == set(parent_ids), "数据库编号与切分编号不一致"
                by_id = {str(row.id): row for row in rows}
                for parent in parents:
                    row = by_id[parent.metadata["parent_id"]]
                    assert row.content == parent.page_content, "父正文保存不完整"
                    assert row.title == parent.metadata["heading_1"], "标题保存错误"
                assert all(child.metadata["parent_id"] in by_id for child in children), "子片段找不到数据库父记录"
                print("通过：父编号、完整正文、标题和子片段关联正确")
                if args.retrieval:
                    from app.modules.knowledge.repositories.document import get_parent_chunks, list_active_version_ids

                    def fetch(ids=parent_ids, workspace_id=None, knowledge_base_id=None):
                        return get_parent_chunks(
                            session,
                            workspace_id=workspace_id or space.id,
                            knowledge_base_id=knowledge_base_id or base.id,
                            parent_ids=ids,
                        )

                    assert not fetch(), "未发布的版本不能返回父正文"
                    assert not list_active_version_ids(session, workspace_id=space.id, knowledge_base_id=base.id)
                    version.status = "published"
                    document.active_version_id = version.id
                    session.flush()
                    historical = DocumentVersion(
                        document_id=document.id, object_key="test/historical", status="published"
                    )
                    session.add(historical)
                    session.flush()
                    assert list_active_version_ids(session, workspace_id=space.id, knowledge_base_id=base.id) == [
                        version.id
                    ]
                    assert not list_active_version_ids(session, workspace_id=uuid4(), knowledge_base_id=base.id)
                    assert not list_active_version_ids(session, workspace_id=space.id, knowledge_base_id=uuid4())
                    requested = list(reversed(parent_ids))
                    found = fetch(requested + requested)
                    assert [row.id for row in found] == requested, "回查必须去重并保留检索顺序"
                    assert not fetch(workspace_id=uuid4()), "不能跨空间回查"
                    assert not fetch(knowledge_base_id=uuid4()), "不能跨知识库回查"
                    assert not fetch([]), "空编号应返回空列表"
                    assert not fetch([uuid4()]), "不存在的父片段应跳过"
                    document.deleted_at = datetime.now(UTC)
                    session.flush()
                    assert not fetch(), "已删除文档不能回查"
                    assert not list_active_version_ids(session, workspace_id=space.id, knowledge_base_id=base.id)
                    document.deleted_at = None
                    document.active_version_id = None
                    session.flush()
                    assert not fetch(), "非生效版本不能回查"
                    assert not list_active_version_ids(session, workspace_id=space.id, knowledge_base_id=base.id)
                    print("通过：检索版本列表排除未发布、历史、已删除及跨空间/知识库记录")
                    print("通过：父正文按命中顺序去重，跨空间、跨知识库、未发布、非生效和删除过滤正确")
                try:
                    with session.begin_nested():
                        duplicate = DocumentParentChunk(
                            version_id=version.id, parent_index=0, title="重复", content="重复"
                        )
                        session.add(duplicate)
                        session.flush()
                except IntegrityError:
                    print("通过：同版本重复父片段序号被数据库拒绝")
                else:
                    raise AssertionError("数据库未拒绝重复序号")
                if args.publish:
                    from app.modules.knowledge.repositories.document import publish_document_version

                    def publish(workspace_id=None, knowledge_base_id=None, version_id=None):
                        return publish_document_version(
                            session,
                            workspace_id=workspace_id or space.id,
                            knowledge_base_id=knowledge_base_id or base.id,
                            document_id=document.id,
                            version_id=version_id or version.id,
                        )

                    document.active_version_id = None
                    version.status = "chunking"
                    session.flush()
                    assert not publish(), "索引未完成时不能发布"
                    assert document.active_version_id is None, "失败发布不能更改生效指针"
                    version.status = "ready"
                    session.flush()
                    assert not publish(workspace_id=uuid4()), "不能跨空间发布"
                    assert not publish(knowledge_base_id=uuid4()), "不能跨知识库发布"
                    assert not publish(version_id=uuid4()), "不存在的版本不能发布"
                    assert publish(), "有父正文的 ready 版本应能发布"
                    session.expire_all()
                    assert document.active_version_id == version.id and version.status == "published"
                    assert not publish(), "本步骤重复发布应返回 False"
                    newer = DocumentVersion(document_id=document.id, object_key="test/newer", status="ready")
                    session.add(newer)
                    session.flush()
                    assert not publish(version_id=newer.id), "没有父正文不能发布"
                    assert document.active_version_id == version.id, "新版本发布失败不能影响原版本"
                    session.add(
                        DocumentParentChunk(version_id=newer.id, parent_index=0, title="新版", content="新版正文")
                    )
                    session.flush()
                    assert publish(version_id=newer.id), "新 ready 版本应能切换生效指针"
                    session.expire_all()
                    assert document.active_version_id == newer.id
                    from app.modules.knowledge.repositories.document import get_parent_chunks

                    assert not get_parent_chunks(
                        session, workspace_id=space.id, knowledge_base_id=base.id, parent_ids=parent_ids
                    ), "切换后旧父正文不应继续返回"
                    print("通过：发布条件、空间范围、版本切换和旧父正文过滤正确")
                if args.live:
                    session.add(Membership(workspace_id=space.id, user_id=user.id, role="owner", status="active"))
                    version.status = "published"  # 只设置临时测试版本，不替代正式发布流程
                    document.active_version_id = version.id
                    session.flush()
                    check_live_search(
                        connection,
                        workspace_id=space.id,
                        knowledge_base_id=base.id,
                        user_id=user.id,
                        document_id=document.id,
                        version_id=version.id,
                        parents=parents,
                        children=children,
                    )
        finally:
            transaction.rollback()
    with Session(engine) as session:
        assert session.scalar(select(DocumentParentChunk.id).where(DocumentParentChunk.id.in_(parent_ids))) is None
    print("通过：测试事务已回滚，没有保留测试父片段")


if __name__ == "__main__":
    main()
