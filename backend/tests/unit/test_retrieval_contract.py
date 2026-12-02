"""检索适配层与来源版本的安全边界。"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.modules.knowledge.exceptions import DocumentNotFoundError
from app.modules.knowledge.services import retrieval
from app.modules.rag import vector_store


def scope():
    """生成互不共享的检索范围。"""
    return dict(workspace_id=uuid4(), knowledge_base_id=uuid4(), version_ids=[uuid4()], parent_ids=[uuid4()])


def test_candidates_are_validated_deduplicated_and_closed():
    """脏向量元数据不能进入 SQL 正文读取。"""
    data = scope()
    parent = data["parent_ids"][0]
    store = MagicMock()
    store.similarity_search.return_value = [
        SimpleNamespace(metadata={"parent_id": value}) for value in [str(parent), "bad", str(uuid4()), str(parent)]
    ]
    with patch.object(vector_store, "create_index_store", return_value=store):
        assert vector_store.search_parent_ids(**data, query="测试", top_k=5) == [parent]
    store.client.close.assert_called_once()


def test_empty_scope_never_opens_store():
    """无有效片段时不得调用外部服务。"""
    data = scope()
    data["parent_ids"] = []
    with patch.object(vector_store, "create_index_store") as factory:
        assert vector_store.search_parent_ids(**data, query="测试", top_k=5) == []
    factory.assert_not_called()


@pytest.mark.parametrize("owned", [True, False])
def test_failed_search_respects_client_ownership(owned):
    """失败也释放自有连接，但不得关闭调用方借出的连接。"""
    store = MagicMock()
    store.similarity_search.side_effect = RuntimeError("unavailable")
    with patch.object(vector_store, "create_index_store", return_value=store), pytest.raises(RuntimeError):
        vector_store.search_parent_ids(**scope(), query="测试", top_k=5, store=None if owned else store)
    assert store.client.close.call_count == int(owned)


def test_source_id_with_changed_version_is_rejected():
    """相同父编号不足以证明生成依据仍是原版本。"""
    parent = uuid4()
    session = MagicMock()
    with (
        patch.object(retrieval, "require_readable_knowledge_base"),
        patch.object(
            retrieval.document_repository,
            "get_parent_chunks",
            return_value=[SimpleNamespace(id=parent, version_id=uuid4())],
        ),
        pytest.raises(DocumentNotFoundError),
    ):
        retrieval.check_answer_sources(
            session,
            workspace_id=uuid4(),
            knowledge_base_id=uuid4(),
            user_id=uuid4(),
            sources=[SimpleNamespace(id=parent, version_id=uuid4())],
        )


def test_permission_and_ranking_regression():
    """复用跨检索期间撤权和排名回查行为测试。"""
    from scripts.check_parent_search import main

    main()
