"""本机真实页面确认流程；仅清理本次对话、草稿和售后单。"""

import argparse
from time import sleep
from uuid import UUID, uuid4

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import delete, select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_draft import TicketDraft
from scripts.manage_p5_demo import BASE, PREFIX, WORKSPACE, api_client


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--url", default="http://127.0.0.1:5173")
    args = parser.parse_args()
    if not args.run:
        print("需要运行中的 API、Redis、前端和真实模型：--run --url http://127.0.0.1:5173")
        return
    marker = f"页面验收-{uuid4().hex}"
    conversation_id = None
    draft_ids = []
    with api_client() as client:
        try:
            response = client.get(f"/api/v1/workspaces/{WORKSPACE}/products", params={"page_size": 10})
            response.raise_for_status()
            body = response.json()
            products = body.get("items", []) if isinstance(body, dict) else body
            product = next(item for item in products if item["status"] == "active")
            response = client.post(f"{PREFIX}/conversations", json={"mode": "agent", "title": marker})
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
                        f"{args.url}/chat/agent?workspaceId={WORKSPACE}&knowledgeBaseId={BASE}&conversationId={conversation_id}"
                    )
                    page.wait_for_load_state("networkidle")
                    question = (
                        f"请查询 SKU {product['sku']} 的产品，检索当前知识库售后服务演示规则，再单独保存一份售后草稿。"
                        f"subject 原样填写：{marker}。用户描述设备无法启动，已检查电源，申请售后检查。"
                        "依据使用本轮检索返回的真实 UUID。演示资料仅作参考，不断言其他型号的维修方法适用。"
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
                    response = client.get(f"{PREFIX}/conversations/{conversation_id}/messages")
                    response.raise_for_status()
                    drafts = [item["draft"] for item in response.json()["items"] if item.get("draft")]
                    assert len(drafts) == 1 and drafts[0]["subject"] == marker
                    draft = drafts[0]
                    draft_ids = [UUID(draft["id"])]
                    with SessionLocal() as session:
                        record = session.get(TicketDraft, draft_ids[0])
                        assert record.status == "pending" and record.evidence_ids
                        assert session.scalar(select(Ticket.id).where(Ticket.source_draft_id == record.id)) is None
                    confirm.click()
                    receipt = page.get_by_text("售后单已创建", exact=False)
                    expect(receipt).to_be_visible(timeout=20000)
                    response = client.post(
                        f"{PREFIX}/ticket-drafts/{draft['id']}/confirm", json={"version": draft["version"]}
                    )
                    response.raise_for_status()
                    ticket_id = response.json()["id"]
                    expect(receipt).to_contain_text(ticket_id)
                    page.reload()
                    expect(page.get_by_text("售后单已创建", exact=False)).to_contain_text(ticket_id, timeout=20000)
                    expect(page.get_by_role("button", name="确认建单", exact=True)).to_have_count(0)
                    with SessionLocal() as session:
                        tickets = list(session.scalars(select(Ticket.id).where(Ticket.source_draft_id == draft_ids[0])))
                        assert tickets == [UUID(ticket_id)]
                    print("通过：页面确认、重复确认同一编号、数据库仅一张售后单、刷新恢复编号", flush=True)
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
                    with SessionLocal() as session, session.begin():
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
