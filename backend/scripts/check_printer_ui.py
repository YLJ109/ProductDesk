"""用临时登录会话只读检查中文知识库、成员和售后工单页面。"""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select

from app.core.config import get_settings
from app.db import model_registry  # noqa: F401
from app.db.session import SessionLocal
from app.modules.auth.models.user import User
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.workspaces.models.workspace import Workspace
from scripts.manage_p5_demo import api_client
from scripts.prepare_printer_corpus import WORKSPACE
from scripts.seed_enterprise_support import OWNER_EMAIL


def main():
    """检查实际接口提供的数据，不发送聊天或修改成员权限。"""
    with SessionLocal() as session:
        uid = session.scalar(select(User.id).where(User.email == OWNER_EMAIL))
        wid = session.scalar(
            select(Workspace.id).where(
                Workspace.owner_id == uid, Workspace.name == WORKSPACE, Workspace.deleted_at.is_(None)
            )
        )
        bases = dict(
            session.execute(
                select(KnowledgeBase.name, KnowledgeBase.id).where(
                    KnowledgeBase.workspace_id == wid, KnowledgeBase.deleted_at.is_(None)
                )
            ).all()
        )
    assert len(bases) == 3
    output = Path("test-artifacts/printer-support")
    output.mkdir(parents=True, exist_ok=True)
    with api_client(wid) as client, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 960})
        context.add_cookies(
            [
                {
                    "name": get_settings().session_cookie_name,
                    "value": client.cookies.get(get_settings().session_cookie_name),
                    "url": "http://localhost:5173",
                    "httpOnly": True,
                    "sameSite": "Lax",
                }
            ]
        )
        page = context.new_page()
        for name, bid in bases.items():
            page.goto(f"http://localhost:5173/w/{wid}/knowledge/{bid}/documents")
            expect(page.locator("tbody tr")).to_have_count(5)
            page.screenshot(path=str(output / f"{name}.png"), full_page=True)
            page.get_by_role("button", name="预览", exact=True).first.click()
            expect(page.locator(".markdown-body")).to_contain_text("资料性质：")
            expect(page.locator(".markdown-body")).to_contain_text("整理日期：2026-12-02")
            page.screenshot(path=str(output / f"{name}-正文.png"), full_page=True)
        for tab, count in (("members", 4), ("invitations", 2)):
            page.goto(f"http://localhost:5173/w/{wid}/manage/{tab}")
            expect(page.locator("tbody tr")).to_have_count(count)
        page.goto(f"http://localhost:5173/w/{wid}/tickets")
        expect(page.locator("tbody tr")).to_have_count(3)
        expect(page.locator("tbody")).to_contain_text("【演示】")
        page.screenshot(path=str(output / "tickets.png"), full_page=True)
        browser.close()
    print("真实页面通过：3 个知识库各 5 篇中文资料及中文预览、4 名成员、2 份演示邀请、3 个演示工单。")


if __name__ == "__main__":
    main()
