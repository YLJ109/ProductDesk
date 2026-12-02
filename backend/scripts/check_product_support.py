"""使用独立 SQLite 验证真实 SQL 产品范围，无外部服务或业务数据写入。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.modules.knowledge.exceptions import DocumentNotFoundError
from app.modules.knowledge.repositories.document import (
    get_parent_chunks,
    list_active_parent_ids,
    list_active_version_ids,
)
from app.modules.knowledge.services import retrieval


class ProductScopeTests(unittest.TestCase):
    def test_model_common_and_invalid_versions(self):
        engine = create_engine("sqlite://")
        wid, bid, selected = uuid4(), uuid4(), uuid4()
        valid, expected = [], []
        with engine.begin() as connection:
            connection.execute(
                text(
                    "CREATE TABLE documents (id CHAR(32), workspace_id CHAR(32), knowledge_base_id CHAR(32), product_id CHAR(32), active_version_id CHAR(32), deleted_at DATETIME)"
                )
            )
            connection.execute(text("CREATE TABLE document_versions (id CHAR(32), document_id CHAR(32), status TEXT)"))
            connection.execute(
                text(
                    "CREATE TABLE document_parent_chunks (id CHAR(32), version_id CHAR(32), parent_index INTEGER, title TEXT, content TEXT, created_at DATETIME)"
                )
            )
            cases = [
                (selected, wid, bid, "published", False, True),
                (None, wid, bid, "published", False, True),
                (uuid4(), wid, bid, "published", False, False),
                (selected, uuid4(), bid, "published", False, False),
                (selected, wid, uuid4(), "published", False, False),
                (selected, wid, bid, "failed", False, False),
                (selected, wid, bid, "published", True, False),
            ]
            for product, space, base, status, deleted, include in cases:
                did, vid, pid = uuid4(), uuid4(), uuid4()
                connection.execute(
                    text("INSERT INTO documents VALUES (:d,:w,:b,:p,:v,:deleted)"),
                    dict(
                        d=did.hex,
                        w=space.hex,
                        b=base.hex,
                        p=product.hex if product else None,
                        v=vid.hex,
                        deleted="2026-01-01" if deleted else None,
                    ),
                )
                connection.execute(
                    text("INSERT INTO document_versions VALUES (:v,:d,:s)"), dict(v=vid.hex, d=did.hex, s=status)
                )
                connection.execute(
                    text("INSERT INTO document_parent_chunks VALUES (:p,:v,0,'章节','测试正文','2026-01-01')"),
                    dict(p=pid.hex, v=vid.hex),
                )
                valid.append(pid)
                if include:
                    expected.append((vid, pid))
        with Session(engine) as session:
            scope = dict(workspace_id=wid, knowledge_base_id=bid, product_id=selected)
            self.assertEqual(set(list_active_version_ids(session, **scope)), {v for v, p in expected})
            self.assertEqual(set(list_active_parent_ids(session, **scope)), {p for v, p in expected})
            self.assertEqual(
                [row.id for row in get_parent_chunks(session, **scope, parent_ids=valid)], [p for v, p in expected]
            )
            self.assertEqual(len(list_active_version_ids(session, workspace_id=wid, knowledge_base_id=bid)), 3)
        engine.dispose()


class SourceContextTests(unittest.TestCase):
    def test_revoked_access_reads_no_parent(self):
        session = MagicMock()
        scope = dict(
            workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), parent_id=uuid4(), version_id=uuid4()
        )
        with (
            patch.object(retrieval, "require_readable_knowledge_base", side_effect=DocumentNotFoundError("不可访问")),
            patch.object(retrieval.document_repository, "get_parent_chunks") as parents,
        ):
            with self.assertRaises(DocumentNotFoundError):
                retrieval.read_source_context(session, **scope)
            parents.assert_not_called()
            session.scalar.assert_not_called()

    def test_old_version_cannot_open(self):
        session = MagicMock()
        scope = dict(
            workspace_id=uuid4(), knowledge_base_id=uuid4(), user_id=uuid4(), parent_id=uuid4(), version_id=uuid4()
        )
        with (
            patch.object(retrieval, "require_readable_knowledge_base"),
            patch.object(
                retrieval.document_repository, "get_parent_chunks", return_value=[SimpleNamespace(version_id=uuid4())]
            ),
        ):
            with self.assertRaises(DocumentNotFoundError):
                retrieval.read_source_context(session, **scope)
            session.scalar.assert_not_called()

    def test_source_contains_filename_and_ordered_context(self):
        session = MagicMock()
        parent_id, version_id = uuid4(), uuid4()
        parent = SimpleNamespace(
            id=parent_id, version_id=version_id, parent_index=2, title="连接网络", content="按手册连接"
        )
        session.scalar.return_value = SimpleNamespace(id=uuid4(), display_name="设备手册", filename="manual.md")
        session.scalars.return_value.all.return_value = [parent]
        with (
            patch.object(retrieval, "require_readable_knowledge_base"),
            patch.object(retrieval.document_repository, "get_parent_chunks", return_value=[parent]),
        ):
            result = retrieval.read_source_context(
                session,
                workspace_id=uuid4(),
                knowledge_base_id=uuid4(),
                user_id=uuid4(),
                parent_id=parent_id,
                version_id=version_id,
            )
        self.assertEqual(result["filename"], "设备手册")
        self.assertEqual(result["sections"][0]["id"], parent_id)
        self.assertEqual(result["sections"][0]["content"], "按手册连接")


if __name__ == "__main__":
    unittest.main(verbosity=2)
