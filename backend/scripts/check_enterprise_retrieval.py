"""读取新空间的真实索引，验证知识库检索闭环。"""

import sys

from sqlalchemy import select

from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.services.retrieval import search_parent_chunks
from app.modules.workspaces.models.workspace import Workspace


def main():
    with SessionLocal() as session:
        uid = session.scalar(select(User.id).where(User.email == "3154524845@qq.com"))
        targets = session.execute(
            select(Workspace.id, KnowledgeBase.id, KnowledgeBase.name, Document.filename)
            .join(KnowledgeBase, KnowledgeBase.workspace_id == Workspace.id)
            .join(Document, Document.knowledge_base_id == KnowledgeBase.id)
            .where(
                Workspace.owner_id == uid,
                Workspace.name.in_(["文件协作服务", "文件同步服务", "消息平台服务"]),
                Document.active_version_id.is_not(None),
            )
        ).all()
    checked = set()
    for wid, bid, name, filename in targets:
        if "--remaining" in sys.argv and (
            filename.startswith("Nextcloud") or (filename.startswith("Syncthing") and name != "原理与支持")
        ):
            checked.add(bid)
            continue
        if bid in checked:
            continue
        with SessionLocal() as session:
            results = search_parent_chunks(
                session,
                workspace_id=wid,
                knowledge_base_id=bid,
                user_id=uid,
                query=filename.removesuffix(".txt"),
                top_k=3,
            )
            assert results, filename
            print(f"真实检索通过：{name} / {filename}，返回 {len(results)} 个知识库片段", flush=True)
        checked.add(bid)
    assert len(checked) == 9, len(checked)


if __name__ == "__main__":
    main()
