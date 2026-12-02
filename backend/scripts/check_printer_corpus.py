"""只读核验中文售后资料发布状态及真实向量检索，不调用回答模型。"""

import json

from sqlalchemy import select

from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.services.retrieval import search_parent_chunks
from app.modules.workspaces.models.workspace import Workspace
from scripts.prepare_printer_corpus import ROOT, WORKSPACE
from scripts.seed_enterprise_support import OWNER_EMAIL

CASES = [
    ("联网与安装", "Windows 11 打印机显示脱机，先检查什么？", "脱机"),
    ("联网与安装", "办公室更换路由器以后无法打印，要收集什么信息？", "路由器"),
    ("故障与耗材", "Toner Low 但字迹清晰，需要立即更换硒鼓吗？", "硒鼓"),
    ("故障与耗材", "Document Jam 是打印纸卡住还是扫描原稿卡住？", "原稿"),
    ("售后受理规范", "创建售后工单前应收集哪些信息？", "信息"),
    ("售后受理规范", "用户尚未复测，可以直接关闭工单吗？", "复测"),
]


def main():
    """核验全部目标文档和跨知识库隔离后的中文命中。"""
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    with SessionLocal() as session:
        uid = session.scalar(select(User.id).where(User.email == OWNER_EMAIL))
        wid = session.scalar(
            select(Workspace.id).where(
                Workspace.owner_id == uid, Workspace.name == WORKSPACE, Workspace.deleted_at.is_(None)
            )
        )
        assert wid, "打印机空间不存在"
        bases = dict(
            session.execute(
                select(KnowledgeBase.name, KnowledgeBase.id).where(
                    KnowledgeBase.workspace_id == wid, KnowledgeBase.deleted_at.is_(None)
                )
            ).all()
        )
        for row in manifest:
            version = session.scalar(
                select(DocumentVersion)
                .join(Document, Document.active_version_id == DocumentVersion.id)
                .where(
                    Document.workspace_id == wid,
                    Document.knowledge_base_id == bases[row["knowledge_base"]],
                    Document.filename == row["file"].split("/")[-1],
                    Document.deleted_at.is_(None),
                )
            )
            assert version and version.status == "published", f"未真实发布：{row['title']}"
        print(f"真实发布通过：{len(manifest)} 篇中文资料", flush=True)
    for name, query, expected in CASES:
        with SessionLocal() as session:
            hits = search_parent_chunks(
                session, workspace_id=wid, knowledge_base_id=bases[name], user_id=uid, query=query, top_k=5
            )
            assert hits and any(expected in hit.content for hit in hits), f"未命中目标内容：{query}"
            print(f"真实检索通过：{name} / {query} / {len(hits)} 个片段", flush=True)
    print(f"入口：http://localhost:5173/support?workspaceId={wid}&knowledgeBaseId={bases['联网与安装']}")


if __name__ == "__main__":
    main()
