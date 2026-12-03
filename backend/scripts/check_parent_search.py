"""验证父子检索编排，模拟外部服务，不调用模型或数据库。"""

import json
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from langchain_core.documents import Document

from app.modules.knowledge.exceptions import KnowledgeBaseNotFoundError
from app.modules.knowledge.services import retrieval as service


def main() -> None:
    if not hasattr(service.document_repository, "list_active_version_ids"):
        raise SystemExit("请先保存 backend/app/modules/knowledge/repositories/document.py 的 list_active_version_ids")
    workspace_id, knowledge_base_id, user_id, parent_id, version_id, old_version_id = [uuid4() for _ in range(6)]
    session, store = MagicMock(), MagicMock()
    active = False

    @contextmanager
    def transaction():
        nonlocal active
        active = True
        try:
            yield
        finally:
            active = False

    session.begin.side_effect = transaction

    def search(*args, **kwargs):
        assert not active, "向量检索期间不应持有数据库事务"
        assert "version_id in " in kwargs["expr"], "必须先过滤版本，再选取排名靠前的子片段"
        allowed = json.JSONDecoder().raw_decode(kwargs["expr"].split("version_id in ", 1)[1])[0]
        assert "parent_id in " not in kwargs["expr"], "不能枚举全库父片段"
        ranked = [
            Document(
                page_content="旧版高分正文", metadata={"parent_id": str(uuid4()), "version_id": str(old_version_id)}
            ),
            Document(
                page_content="命中的子正文", metadata={"parent_id": str(parent_id), "version_id": str(version_id)}
            ),
        ]
        return [child for child in ranked if child.metadata["version_id"] in allowed][: kwargs["k"]]

    def run(query="  如何上传？  "):
        return service.search_parent_chunks(
            session,
            store,
            workspace_id=workspace_id,
            knowledge_base_id=knowledge_base_id,
            user_id=user_id,
            query=query,
            top_k=5,
        )

    with patch.object(service, "require_readable_knowledge_base") as permission:
        with (
            patch.object(service.document_repository, "get_parent_chunks") as fetch,
            patch.object(service.document_repository, "list_active_version_ids", return_value=[version_id]) as versions,
            patch.object(
                service.document_repository, "list_active_parent_ids", side_effect=AssertionError("禁止枚举全库父编号")
            ),
        ):
            fetch.return_value = [SimpleNamespace(id=parent_id, content="完整父正文")]
            store.similarity_search.side_effect = search
            results = run()
            assert results[0].content == "完整父正文", "应返回父正文，而不是子正文"
            assert permission.call_count == 2, "检索前后都应鉴权"
            session.expire_all.assert_called_once()
            kwargs = store.similarity_search.call_args.kwargs
            assert str(workspace_id) in kwargs["expr"] and str(knowledge_base_id) in kwargs["expr"]
            assert str(version_id) in kwargs["expr"] and str(old_version_id) not in kwargs["expr"], "只搜索有效版本"
            versions.assert_called_once_with(session, workspace_id=workspace_id, knowledge_base_id=knowledge_base_id)
            assert 5 <= kwargs["k"] <= 500 and kwargs["fetch_k"] >= 5, "两路候选数不能少于最终子片段数"
            assert store.similarity_search.call_args.args[0] == "如何上传？", "应去除问题首尾空白"
            assert fetch.call_args.kwargs["parent_ids"] == [parent_id], "父编号应转换为 UUID"
            print("通过：两次鉴权、范围过滤、无长事务和父正文回查")

            store.reset_mock()
            results = service.search_parent_chunks(
                session,
                store,
                workspace_id=workspace_id,
                knowledge_base_id=knowledge_base_id,
                user_id=user_id,
                query="上传",
                top_k=1,
            )
            assert results[0].id == parent_id, "旧片段排名更高时，也不能挤掉有效版本的结果"
            assert fetch.call_args.kwargs["parent_ids"] == [parent_id]
            print("通过：旧版排名靠前时，仍能召回当前版本")

            versions.return_value = []
            store.reset_mock()
            fetch.reset_mock()
            assert run() == []
            store.similarity_search.assert_not_called()
            fetch.assert_not_called()
            versions.return_value = [version_id]
            print("通过：没有生效版本时，不调用向量服务")

            permission.reset_mock()
            fetch.reset_mock()
            store.reset_mock()
            permission.side_effect = KnowledgeBaseNotFoundError("无权限")
            try:
                run()
            except KnowledgeBaseNotFoundError:
                pass
            else:
                raise AssertionError("无权限时应拒绝")
            store.similarity_search.assert_not_called()
            fetch.assert_not_called()
            print("通过：无权限时不调用向量服务")

            permission.side_effect = [None, KnowledgeBaseNotFoundError("检索期间已撤权")]
            try:
                run()
            except KnowledgeBaseNotFoundError:
                pass
            else:
                raise AssertionError("撤权后不能继续返回正文")
            fetch.assert_not_called()
            print("通过：检索期间撤权后拒绝读取父正文")

            permission.side_effect = None
            store.similarity_search.side_effect = None
            store.similarity_search.return_value = []
            fetch.return_value = []
            assert run() == [], "没有命中时应返回空列表"
            print("通过：无命中返回空列表")

            store.reset_mock()
            try:
                run("   ")
            except ValueError:
                pass
            else:
                raise AssertionError("空问题应拒绝")
            store.similarity_search.assert_not_called()
            print("通过：空问题不会触发模型调用")


if __name__ == "__main__":
    main()
