"""使用短期本地会话只读验收真实演示数据，结束即撤销凭证。"""

import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select

from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.auth.models.user import User
from app.modules.auth.services import session as auth
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.workspaces.models.workspace import Workspace


def main():
    with SessionLocal() as session:
        uid = session.scalar(select(User.id).where(User.email == "3154524845@qq.com"))
        wid = session.scalar(
            select(Workspace.id).where(
                Workspace.owner_id == uid, Workspace.name == "文件协作服务", Workspace.deleted_at.is_(None)
            )
        )
        bid = session.scalar(
            select(KnowledgeBase.id).where(KnowledgeBase.workspace_id == wid, KnowledgeBase.name == "用户操作")
        )
    with SessionLocal() as session:
        token = auth.issue_login_session(session, redis_client, uid)
    output = Path("test-artifacts/enterprise-live")
    output.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            context = browser.new_context(viewport={"width": 1600, "height": 1000})
            context.add_cookies(
                [
                    {
                        "name": get_settings().session_cookie_name,
                        "value": token,
                        "url": "http://localhost:5173",
                        "httpOnly": True,
                        "sameSite": "Lax",
                    }
                ]
            )
            page = context.new_page()
            page.goto(f"http://localhost:5173/support?workspaceId={wid}&knowledgeBaseId={bid}")
            expect(page.locator(".conversation-list .scope-bar .select-leading-icon")).to_have_count(2)
            expect(page.locator(".answer-inspector")).to_have_count(0)
            expect(page.get_by_role("button", name="资料", exact=True)).to_have_count(0)
            page.screenshot(path=str(output / "assistant.png"), full_page=True)
            for tab in ("members", "invitations"):
                page.goto(f"http://localhost:5173/w/{wid}/manage/{tab}")
                expect(page.locator("tbody tr")).to_have_count(4 if tab == "members" else 2)
                page.screenshot(path=str(output / f"{tab}.png"), full_page=True)
            page.goto(f"http://localhost:5173/w/{wid}/tickets")
            expect(page.locator("tbody tr")).to_have_count(3)
            page.get_by_role("button", name="查看详情", exact=True).first.click()
            expect(
                page.get_by_role("region", name="工单详情").locator(".resource-actions .inline-actions button")
            ).to_have_count(2)
            page.screenshot(path=str(output / "ticket.png"), full_page=True)
            page.goto(
                "http://localhost:5173/support?workspaceId=c94e6a97-9ada-4d9c-bf11-d5f42b9df5e3&knowledgeBaseId=8fda349f-ffe5-4116-ae0f-8a3b0a613fe9&conversationId=9fe287d8-3ed2-45ee-8667-85366a825555"
            )
            expect(page.locator(".conversation-heading")).to_be_visible()
            expect(page).not_to_have_url(re.compile("9fe287d8-3ed2-45ee-8667-85366a825555"))
            expect(page.locator(".message-error")).to_have_count(0)
            browser.close()
            print("通过：真实接口简化聊天、空间图标、4名成员、2份邀请、3张工单及管理按钮；未发消息或改业务记录")
    finally:
        auth.revoke_session(redis_client, token)


if __name__ == "__main__":
    main()
