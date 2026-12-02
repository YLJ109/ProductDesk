"""独立测试文档：真实 Worker 失败、页面重试、发布与检索；需 --run 才执行。"""

import argparse
from io import BytesIO
from socket import create_connection
from time import monotonic, sleep
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.integrations import storage
from app.modules.knowledge.dispatch import enqueue_index_job
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.repositories.job import get_queued_index_job_id
from app.modules.knowledge.services.processing import run_parse_job
from app.modules.rag.vector_store import create_index_store
from scripts.manage_p5_demo import BASE, PREFIX, WORKSPACE, api_client


def check_services():
    """创建测试数据前检查端口；端口可连不代表 Worker 已就绪。"""
    for name, host, port, command in (
        ("后端", "127.0.0.1", 8000, "在 backend 目录运行 uv run python -X utf8 -m scripts.start_backend"),
        ("前端", "localhost", 5173, "在 frontend 目录运行 pnpm dev"),
    ):
        try:
            with create_connection((host, port), timeout=3):
                pass
        except OSError:
            raise SystemExit(f"{name}端口 {port} 无法连接。请先{command}，保持终端开启，再重跑测试。") from None


def wait_job(job_id, expected):
    deadline = monotonic() + 180
    while monotonic() < deadline:
        with SessionLocal() as session:
            job = session.get(Job, job_id)
            status, attempt = job.status, job.attempt
        if status == expected:
            return attempt
        if expected == "succeeded" and status == "failed":
            raise RuntimeError("重试仍失败，请检查 Worker 日志")
        sleep(1)
    raise TimeoutError(f"任务未在 180 秒内达到 {expected}，当前 {status}；检查 Worker")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="写入独立测试文档，调用真实 Worker、Embedding 和 Milvus")
    args = parser.parse_args()
    if not args.run:
        print("先启动后端及前端，再加 --run。仅操作新建测试文档；结束后软删除，保留故障记录。")
        return

    check_services()
    document_id, version_id, parse_id = uuid4(), uuid4(), uuid4()
    filename = f"索引恢复验收-{document_id.hex[:8]}.md"
    source = "# 索引恢复验收\n\n故障代号 RETRY-917，恢复步骤是检查接线后重新建立索引。"
    store = None
    created = False
    with api_client() as client:
        # 先验证 API 会话，随后创建专属文档，不改已有资料。
        stored = storage.save_upload(BytesIO(source.encode("utf-8")))
        try:
            with SessionLocal() as session, session.begin():
                session.add(
                    Document(
                        id=document_id,
                        workspace_id=WORKSPACE,
                        knowledge_base_id=BASE,
                        filename=filename,
                        content_hash=stored.content_hash,
                        size_bytes=stored.size_bytes,
                    )
                )
                session.flush()
                session.add(DocumentVersion(id=version_id, document_id=document_id, object_key=stored.object_key))
                session.flush()
                session.add(
                    Job(id=parse_id, workspace_id=WORKSPACE, document_version_id=version_id, type="parse_document")
                )
            created = True
            print(f"测试文档：{filename} | {document_id}", flush=True)
            with SessionLocal() as session:
                assert run_parse_job(session, workspace_id=WORKSPACE, job_id=parse_id)
                index_id = get_queued_index_job_id(session, workspace_id=WORKSPACE, parse_job_id=parse_id)
                assert index_id is not None
            broken_key = storage.save_parsed_content(version_id, b'{"invalid": true}')
            with SessionLocal() as session, session.begin():
                version = session.get(DocumentVersion, version_id)
                valid_key = version.parsed_object_key
                version.parsed_object_key = broken_key
            enqueue_index_job(workspace_id=WORKSPACE, job_id=index_id)
            first_attempt = wait_job(index_id, "failed")
            print("通过：真实 Worker 读取损坏测试产物后标记失败", flush=True)

            with SessionLocal() as session, session.begin():
                session.get(DocumentVersion, version_id).parsed_object_key = valid_key
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="msedge")
                try:
                    context = browser.new_context()
                    name = get_settings().session_cookie_name
                    context.add_cookies(
                        [{"name": name, "value": client.cookies.get(name), "url": "http://localhost:5173"}]
                    )
                    page = context.new_page()
                    page.goto(f"http://localhost:5173/w/{WORKSPACE}/knowledge/{BASE}/documents")
                    row = page.get_by_role("row").filter(has_text=filename)
                    row.get_by_role("button", name="预览", exact=True).click()
                    dialog = page.get_by_role("dialog", name=filename)
                    expect(dialog.get_by_text("索引失败", exact=True)).to_be_visible(timeout=15000)
                    expect(dialog.locator(".markdown-body")).to_contain_text("RETRY-917")
                    dialog.get_by_role("button", name="重新索引", exact=True).click()
                    expect(dialog.get_by_text("索引完成", exact=True)).to_be_visible(timeout=180000)
                    print("通过：页面重试后，真实 Worker 完成索引", flush=True)
                finally:
                    browser.close()
            assert wait_job(index_id, "succeeded") == first_attempt + 1
            with SessionLocal() as session:
                assert session.get(DocumentVersion, version_id).status == "published"
                assert session.get(Document, document_id).active_version_id == version_id
            response = client.post(f"{PREFIX}/search", json={"query": "RETRY-917 恢复步骤", "top_k": 10})
            response.raise_for_status()
            assert any(hit["version_id"] == str(version_id) for hit in response.json()), "未检索到恢复后的测试版本"
            print("通过：发布、生效版本、执行次数与真实混合检索", flush=True)
        finally:
            if created:
                with SessionLocal() as session, session.begin():
                    document = session.get(Document, document_id)
                    document.deleted_at = func.now()
                    document.active_version_id = None
                    active = session.scalar(
                        select(Job.id).where(
                            Job.document_version_id == version_id, Job.status.in_(["queued", "running"])
                        )
                    )
                if active:
                    print(f"测试文档已软删除；任务 {active} 尚未结束，保留产物供排查，未执行向量清理。")
                else:
                    store = create_index_store()
                    try:
                        condition = f'workspace_id == "{WORKSPACE}" and document_id == "{document_id}"'
                        store.client.delete(collection_name=store.collection_name, filter=condition, timeout=30)
                        print("测试文档已软删除，专属向量已清理；源文件及任务记录保留供排查。")
                    finally:
                        store.client.close()
            else:
                storage.delete_upload(stored.object_key)


if __name__ == "__main__":
    main()
