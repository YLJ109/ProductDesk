"""从恢复后的 PostgreSQL 父片段重建派生索引，仅允许空向量集合。"""

import argparse
import json

from langchain_core.documents import Document as Chunk
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_parent_chunk import DocumentParentChunk
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.rag.chunker import split_parent_chunks
from app.modules.rag.vector_store import add_document_chunks, create_index_store


def rebuild(*, expected_database: str, apply: bool = False):
    """调用者负责停写；不修改关系数据，不删除或覆盖既有集合。"""
    settings = get_settings()
    if expected_database != settings.milvus_database or expected_database == "default":
        raise ValueError("必须指定匹配的独立恢复向量数据库，禁止 default")
    query = (
        select(Document, DocumentParentChunk)
        .join(DocumentVersion, Document.active_version_id == DocumentVersion.id)
        .join(DocumentParentChunk, DocumentParentChunk.version_id == DocumentVersion.id)
        .where(Document.deleted_at.is_(None), DocumentVersion.status == "published")
    )
    report = {"parents": 0, "children": 0, "applied": apply}
    store = create_index_store() if apply else None
    try:
        if store is not None and store.col is not None:
            raise ValueError("目标向量集合已存在，拒绝覆盖；请使用新的恢复数据库")
        after = None
        while True:
            batch = query.order_by(DocumentParentChunk.id).limit(100)
            if after is not None:
                batch = batch.where(DocumentParentChunk.id > after)
            with SessionLocal() as session:
                rows = session.execute(batch).all()
            if not rows:
                break
            # 网络调用不占用数据库事务；按稳定父编号分批，停写窗口内读取。
            for doc, parent in rows:
                report["parents"] += 1
                if store is not None:
                    children = split_parent_chunks(
                        [
                            Chunk(
                                page_content=parent.content,
                                metadata={
                                    "parent_id": str(parent.id),
                                    "parent_index": parent.parent_index,
                                    "title": parent.title,
                                },
                            )
                        ],
                        chunk_size=settings.chunk_size,
                        chunk_overlap=settings.chunk_overlap,
                    )
                    add_document_chunks(
                        store,
                        children,
                        workspace_id=doc.workspace_id,
                        knowledge_base_id=doc.knowledge_base_id,
                        document_id=doc.id,
                        version_id=parent.version_id,
                    )
                    report["children"] += len(children)
            after = rows[-1][1].id
        return report
    finally:
        if store is not None:
            store.client.close()


def main():
    """默认只报告规模；密钥和连接配置从部署环境读取。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expect-database", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(rebuild(expected_database=args.expect_database, apply=args.apply)))


if __name__ == "__main__":
    main()
