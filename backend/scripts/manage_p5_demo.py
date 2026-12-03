"""本次授权的演示资料整理：上传、检查、移除四份旧资料、真实流式验证。"""

import argparse
import json
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from time import monotonic
from uuid import UUID, uuid4

import httpx
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.auth.services import session as auth
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.rag.vector_store import create_index_store
from app.modules.workspaces.models.membership import Membership

WORKSPACE = UUID("c94e6a97-9ada-4d9c-bf11-d5f42b9df5e3")
BASE = UUID("8fda349f-ffe5-4116-ae0f-8a3b0a613fe9")
OLD_IDS = [
    UUID(value)
    for value in (
        "695db6fe-60f2-4414-a8fd-0da7c63732f8",
        "2f960371-56bb-40a7-968b-c113bf103fd8",
        "76de9812-dfd0-4730-ba3b-ae13ee3099a4",
        "1b21086f-f21f-463c-a906-d42fb1be463c",
    )
]
DIRECTORY = Path(__file__).resolve().parents[1] / "test-artifacts" / "p5-demo"
PREFIX = f"/api/v1/workspaces/{WORKSPACE}/knowledge-bases/{BASE}"


@contextmanager
def api_client(workspace_id=WORKSPACE, *, base_url="http://127.0.0.1:8000"):
    # 本地管理操作使用已有空间所有者，临时会话用后立即撤销，不读取浏览器凭证。
    with SessionLocal() as session:
        user_id = session.scalar(
            select(Membership.user_id).where(
                Membership.workspace_id == workspace_id, Membership.role == "owner", Membership.status == "active"
            )
        )
    if user_id is None:
        raise RuntimeError("目标空间没有有效所有者")
    with SessionLocal() as session:
        token = auth.issue_login_session(session, redis_client, user_id)
    try:
        with httpx.Client(base_url=base_url, timeout=180, trust_env=False) as client:
            client.cookies.set(get_settings().session_cookie_name, token)
            response = client.get("/api/v1/auth/csrf")
            response.raise_for_status()
            client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
            yield client
    finally:
        auth.revoke_session(redis_client, token)


def cases():
    return json.loads((DIRECTORY / "cases.json").read_text(encoding="utf-8"))


def demo_documents(session):
    names = [case["file"] for case in cases()]
    return session.scalars(
        select(Document).where(
            Document.workspace_id == WORKSPACE,
            Document.knowledge_base_id == BASE,
            Document.deleted_at.is_(None),
            Document.filename.in_(names),
        )
    ).all()


def upload():
    with api_client() as client:
        for case in cases():
            path = DIRECTORY / case["file"]
            with SessionLocal() as session:
                existing = next((doc for doc in demo_documents(session) if doc.filename == path.name), None)
                if existing:
                    if existing.content_hash != sha256(path.read_bytes()).hexdigest():
                        raise RuntimeError(f"已有同名但内容不同的文件：{path.name}")
                    print(f"已上传，跳过：{path.name}", flush=True)
                    continue
            with path.open("rb") as source:
                response = client.post(f"{PREFIX}/documents", files={"file": (path.name, source)})
            response.raise_for_status()
            result = response.json()
            print(f"上传成功：{path.name} | 文档 {result['document']['id']} | 任务 {result['job']['id']}", flush=True)


def status(require_ready=False):
    with SessionLocal() as session:
        documents = demo_documents(session)
        ready = len(documents) == 3
        for document in documents:
            versions = session.scalars(select(DocumentVersion).where(DocumentVersion.document_id == document.id)).all()
            for version in versions:
                jobs = session.scalars(select(Job).where(Job.document_version_id == version.id)).all()
                print(f"{document.filename} | {version.status} | 生效={document.active_version_id == version.id}")
                print("  " + "; ".join(f"{job.type}={job.status}/{job.error_code or '-'}" for job in jobs))
            ready = ready and any(v.id == document.active_version_id and v.status == "published" for v in versions)
        if require_ready and not ready:
            raise RuntimeError("三份新资料尚未全部发布，不移除旧资料")
        return ready


def retire():
    status(require_ready=True)
    with SessionLocal() as session, session.begin():
        documents = session.scalars(
            select(Document)
            .where(Document.id.in_(OLD_IDS), Document.workspace_id == WORKSPACE, Document.knowledge_base_id == BASE)
            .with_for_update()
        ).all()
        if len(documents) != 4:
            raise RuntimeError("旧文档范围与预期不一致，中止")
        version_ids = session.scalars(select(DocumentVersion.id).where(DocumentVersion.document_id.in_(OLD_IDS))).all()
        running = session.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.document_version_id.in_(version_ids), Job.status == "running")
        )
        if running:
            raise RuntimeError("旧文档还有运行任务，中止移除")
        backup = DIRECTORY / "retired-documents.json"
        if not backup.exists():
            backup.write_text(
                json.dumps(
                    [
                        {
                            "id": str(doc.id),
                            "filename": doc.filename,
                            "active_version_id": str(doc.active_version_id) if doc.active_version_id else None,
                        }
                        for doc in documents
                    ],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        for document in documents:
            document.deleted_at = func.now()
            document.active_version_id = None
    print("已从当前知识库软删除四份旧文档；原文件与版本历史保留。")
    store = create_index_store()
    try:
        condition = f'workspace_id == "{WORKSPACE}" and knowledge_base_id == "{BASE}" and document_id in '
        condition += json.dumps([str(value) for value in OLD_IDS])
        prefix = get_settings().milvus_collection_prefix + "_"
        for collection in store.client.list_collections():
            if not collection.startswith(prefix):
                continue
            result = store.client.delete(collection_name=collection, filter=condition, timeout=30)
            print(f"旧向量清理：{collection} | {result}")
    finally:
        store.client.close()


@contextmanager
def verified_conversation_stream(client, question):
    """验证使用受预算和用量治理的会话入口，仅软删除本次创建的会话。"""
    response = client.post(f"{PREFIX}/conversations", json={"mode": "knowledge", "title": "演示资料验收"})
    response.raise_for_status()
    path = f"{PREFIX}/conversations/{response.json()['id']}"
    try:
        with client.stream(
            "POST", f"{path}/messages/stream", json={"content": question, "request_id": str(uuid4())}
        ) as stream:
            yield stream
    finally:
        client.delete(path).raise_for_status()


def verify():
    status(require_ready=True)
    results = []
    with api_client() as client:
        listing = client.get(f"{PREFIX}/documents", params={"page_size": 100})
        listing.raise_for_status()
        assert listing.json()["total"] == 3, "页面文档列表应只剩三份新测试资料"
        with SessionLocal() as session:
            expected = {doc.filename: str(doc.active_version_id) for doc in demo_documents(session)}
        for case in cases():
            started, first = monotonic(), None
            event, answer, sources, chunks, done = "", "", [], 0, False
            with verified_conversation_stream(client, case["question"]) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data = json.loads(line[5:])
                        if event == "sources":
                            sources = data
                        elif event == "delta":
                            first = first if first is not None else monotonic() - started
                            chunks += 1
                            answer += data["text"]
                        elif event == "error":
                            raise RuntimeError(data["message"])
                        elif event == "done":
                            done = True
            elapsed = monotonic() - started
            assert done and chunks >= 1 and answer.strip(), "流式回答未正常完成"
            assert expected[case["file"]] in [source["version_id"] for source in sources], "未召回目标文件"
            result = {
                **case,
                "answer": answer,
                "sources": sources,
                "chunks": chunks,
                "first_text_seconds": round(first, 2),
                "total_seconds": round(elapsed, 2),
            }
            results.append(result)
            print(f"通过：{case['file']} | {chunks} 段 | 首段 {first:.2f}s / 总计 {elapsed:.2f}s\n{answer}", flush=True)
    (DIRECTORY / "live-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["upload", "status", "retire", "verify"])
    args = parser.parse_args()
    {"upload": upload, "status": status, "retire": retire, "verify": verify}[args.action]()
