"""P7 真实页面持久审批：模型生成、刷新恢复、新接口确认/取消与精确清理。"""

import argparse
import asyncio
from pathlib import Path
from time import sleep
from uuid import UUID, uuid4

import httpx
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.db.checkpoints import async_checkpointer
from app.db.session import SessionLocal
from app.modules.agent.models import AgentRun
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_draft import TicketDraft
from scripts.manage_p5_demo import api_client


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--url", default="http://localhost:5173")
    parser.add_argument("--decision", choices=("confirm", "cancel"), default="confirm")
    parser.add_argument("--workspace-id", type=UUID, default=UUID("1ce2e9e9-6606-42b2-bf14-d7b778eb8dfc"))
    parser.add_argument("--knowledge-base-id", type=UUID, default=UUID("3c1743f2-9bd5-4251-a438-6079b1435b65"))
    args = parser.parse_args()
    workspace_id, base_id = args.workspace_id, args.knowledge_base_id
    prefix = f"/api/v1/workspaces/{workspace_id}/knowledge-bases/{base_id}"
    if not args.run:
        print("需要运行中的 API、Redis、前端和真实模型：--run --url http://localhost:5173")
        return
    # 先检查服务，避免创建了测试会话才发现页面无法访问。
    for label, url in (("API", "http://127.0.0.1:8000/api/v1/auth/csrf"), ("前端", args.url)):
        try:
            response = httpx.get(url, timeout=5, trust_env=False)
            if response.status_code >= 500:
                raise RuntimeError(f"HTTP {response.status_code}")
        except (httpx.HTTPError, RuntimeError) as exc:
            hint = (
                "请先在另一个终端运行 uv run python -X utf8 -m scripts.start_backend，保持终端开启；"
                "若启动后退出，请检查该终端的启动错误。"
                if label == "API"
                else "请使用 Vite 终端显示的 Local 地址；localhost 与 127.0.0.1 可能监听不同地址。"
            )
            raise SystemExit(f"{label} 无法访问：{url}（{type(exc).__name__}）。{hint}") from exc
    marker = f"P7页面验收-{uuid4().hex}"
    conversation_id = None
    draft_ids = []
    with api_client(workspace_id) as client:
        try:
            response = client.get(f"/api/v1/workspaces/{workspace_id}/products", params={"page_size": 10})
            response.raise_for_status()
            body = response.json()
            products = body.get("items", []) if isinstance(body, dict) else body
            product = next(item for item in products if item["status"] == "active")
            response = client.post(f"{prefix}/conversations", json={"mode": "agent", "title": marker})
            response.raise_for_status()
            conversation_id = UUID(response.json()["id"])
            print(f"测试对话：{conversation_id}", flush=True)
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="msedge")
                try:
                    context = browser.new_context(viewport={"width": 1366, "height": 900})
                    name = get_settings().session_cookie_name
                    context.add_cookies([{"name": name, "value": client.cookies.get(name), "url": args.url}])
                    page = context.new_page()
                    streams = []
                    page.on(
                        "response",
                        lambda response: (
                            streams.append(response.status) if response.url.endswith("/messages/stream") else None
                        ),
                    )
                    page.goto(
                        f"{args.url}/support?workspaceId={workspace_id}&knowledgeBaseId={base_id}&conversationId={conversation_id}"
                    )
                    page.wait_for_load_state("networkidle")
                    question = (
                        f"请查询 SKU {product['sku']} 的产品，检索当前知识库连接与心跳排查资料，再单独保存一份售后草稿。"
                        f"subject 原样填写：{marker}。这是内部验收场景：客户端连接间歇断开，已检查网络，申请技术支持检查。"
                        "依据使用本轮检索返回的真实 UUID。依据官方连接与心跳文档，不虚构保修政策或实际客户记录。"
                        "我已明确要求保存草稿，不要再次询问。不要创建正式售后单。"
                    )
                    page.get_by_role("textbox", name="问题", exact=True).fill(question)
                    expect(page.get_by_role("button", name="发送", exact=True)).to_be_enabled(timeout=15000)
                    page.get_by_role("textbox", name="问题", exact=True).press("Enter")
                    expect(page.get_by_role("button", name="停止回答", exact=True)).to_be_visible(timeout=10000)
                    page.wait_for_function("document.querySelector('.confirm-ticket, .message-error')", timeout=180000)
                    error = page.locator(".message-error")
                    assert error.count() == 0, f"页面错误：{error.first.inner_text()}"
                    confirm = page.get_by_role("button", name="确认建单", exact=True)
                    expect(confirm).to_be_enabled(timeout=180000)
                    assert 200 in streams, "真实流式接口未返回成功状态"
                    print("通过：真实页面发问、SSE 接口成功、草稿卡片与确认按钮", flush=True)
                    response = client.get(f"{prefix}/conversations/{conversation_id}/messages")
                    response.raise_for_status()
                    drafts = [item["draft"] for item in response.json()["items"] if item.get("draft")]
                    assert len(drafts) == 1 and drafts[0]["subject"] == marker
                    draft = drafts[0]
                    draft_ids = [UUID(draft["id"])]
                    with SessionLocal() as session:
                        record = session.get(TicketDraft, draft_ids[0])
                        assert record.status == "pending" and record.evidence_ids
                        assert session.scalar(select(Ticket.id).where(Ticket.source_draft_id == record.id)) is None
                    # 刷新丢弃组件内存，再从历史消息找回同一审批。
                    page.reload()
                    expect(confirm).to_be_enabled(timeout=20000)
                    messages = client.get(f"{prefix}/conversations/{conversation_id}/messages")
                    messages.raise_for_status()
                    message = next(item for item in messages.json()["items"] if item.get("draft"))
                    run_response = client.post(
                        f"{prefix}/agent/conversations/{conversation_id}/approval",
                        json={"request_id": message["request_id"]},
                    )
                    run_response.raise_for_status()
                    run = run_response.json()
                    assert run["ticket_draft_id"] == draft["id"] and run["status"] == "waiting"
                    resume_path = f"{prefix}/agent/conversations/{conversation_id}/runs/{run['id']}/resume"
                    actions = []
                    page.on(
                        "request", lambda request: actions.append(request.url) if request.method == "POST" else None
                    )
                    action = (
                        confirm
                        if args.decision == "confirm"
                        else page.get_by_role("button", name="取消草稿", exact=True)
                    )
                    action.click()
                    expected = "已确认" if args.decision == "confirm" else "已取消"
                    expect(page.locator(".draft header")).to_contain_text(expected, timeout=20000)
                    repeated = client.post(
                        resume_path, json={"decision": args.decision, "draft_version": run["draft_version"]}
                    )
                    repeated.raise_for_status()
                    result = repeated.json()
                    assert any(url.endswith(f"/runs/{run['id']}/resume") for url in actions)
                    assert not any("/ticket-drafts/" in url for url in actions), "页面仍调用旧直接确认接口"
                    page.reload()
                    expect(page.locator(".draft header")).to_contain_text(expected, timeout=20000)
                    expect(page.get_by_role("button", name="确认建单", exact=True)).to_have_count(0)
                    with SessionLocal() as session:
                        tickets = list(session.scalars(select(Ticket.id).where(Ticket.source_draft_id == draft_ids[0])))
                        stored = session.get(AgentRun, UUID(run["id"]))
                        assert stored.status == ("completed" if args.decision == "confirm" else "cancelled")
                    if args.decision == "confirm":
                        ticket_id = result["ticket"]["id"]
                        expect(page.get_by_text("售后单已创建", exact=False)).to_contain_text(ticket_id)
                        assert tickets == [UUID(ticket_id)]
                    else:
                        assert tickets == [] and result["ticket"] is None
                    output = Path("test-artifacts/p7-live")
                    output.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=str(output / f"{args.decision}-desktop.png"))
                    page.set_viewport_size({"width": 390, "height": 844})
                    page.screenshot(path=str(output / f"{args.decision}-mobile.png"))
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    print(
                        f"通过：真实生成、刷新找回审批、页面 {args.decision}、同决定重试、数据库与页面终态一致",
                        flush=True,
                    )
                finally:
                    browser.close()
        finally:
            if conversation_id:
                # 页面断开后等待生成收尾，避免与仍在运行的流争抢清理数据。
                ready = False
                for _ in range(15):
                    with SessionLocal() as session:
                        rows = list(session.scalars(select(Message).where(Message.conversation_id == conversation_id)))
                        ready = all(row.status != "generating" for row in rows)
                        draft_ids = list(set(draft_ids) | {row.ticket_draft_id for row in rows if row.ticket_draft_id})
                    if ready:
                        break
                    sleep(1)
                if ready:
                    with SessionLocal() as session:
                        run_ids = list(
                            session.scalars(select(AgentRun.id).where(AgentRun.conversation_id == conversation_id))
                        )

                    async def clean_checkpoints():
                        async with async_checkpointer() as saver:
                            for run_id in run_ids:
                                await saver.adelete_thread(str(run_id))

                    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
                        runner.run(clean_checkpoints())
                    with SessionLocal() as session, session.begin():
                        session.execute(delete(AgentRun).where(AgentRun.conversation_id == conversation_id))
                        session.execute(delete(Message).where(Message.conversation_id == conversation_id))
                        if draft_ids:
                            session.execute(delete(Ticket).where(Ticket.source_draft_id.in_(draft_ids)))
                            session.execute(delete(TicketDraft).where(TicketDraft.id.in_(draft_ids)))
                        session.execute(delete(Conversation).where(Conversation.id == conversation_id))
                    print("已清理本次对话、关联草稿和测试售后单；临时登录会话随后撤销", flush=True)
                else:
                    print(f"生成仍未收尾，保留测试对话 {conversation_id}，避免与后台任务冲突", flush=True)


if __name__ == "__main__":
    main()
