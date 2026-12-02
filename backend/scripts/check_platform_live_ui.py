"""连接一次性隔离服务，验证真实浏览器、HTTP、PostgreSQL 和 Redis。"""

from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:18091"


def main():
    """不拦截 API；由临时测试入口设置会话，登录表单不在本轮范围。"""
    output = Path("test-artifacts/platform-live")
    output.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            admin = browser.new_context(viewport={"width": 1440, "height": 900})
            normal = browser.new_context()
            page = admin.new_page()

            def check_surface(name):
                for width in (1440, 390):
                    page.set_viewport_size({"width": width, "height": 900})
                    assert page.locator("main.content").evaluate("el => getComputedStyle(el).paddingLeft") == (
                        "24px" if width > 640 else "16px"
                    )
                    assert page.locator("main.content h1:not(.sr-only):visible").count() == 0
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    page.screenshot(path=str(output / f"{name}-{width}.png"))
                page.set_viewport_size({"width": 1440, "height": 900})

            page.goto(BASE + "/__test/session/admin")
            expect(page.get_by_text("受保护", exact=True)).to_be_visible()
            check_surface("users")
            other = normal.new_page()
            other.goto(BASE + "/__test/session/user")
            expect(other.get_by_text("此页面仅限平台管理员访问。", exact=True)).to_be_visible()
            for endpoint in ("users", "workspaces", "tasks", "audits"):
                assert normal.request.get(BASE + "/api/v1/platform/" + endpoint).status == 403
            row = page.get_by_role("row").filter(has_text="browser-user@example.com")
            row.get_by_role("button", name="停用", exact=True).click()
            page.get_by_role("button", name="取消", exact=True).click()
            for action, reason in (("停用", "浏览器停用验收"), ("启用", "浏览器恢复验收")):
                row.get_by_role("button", name=action, exact=True).click()
                page.get_by_label("操作原因").fill(reason)
                with page.expect_response(lambda r: r.request.method == "PATCH") as response:
                    page.get_by_role("button", name="确认变更", exact=True).click()
                assert response.value.status == 200
                expect(page.get_by_role("dialog")).not_to_be_visible()
                assert normal.request.get(BASE + "/api/v1/platform/users").status == 401
            assert admin.request.post(BASE + "/__test/verify").json() == {"verified": True}
            page.get_by_role("link", name="空间", exact=True).click()
            expect(page.get_by_text("浏览器隔离验收空间", exact=True)).to_be_visible()
            expect(page.get_by_text("不应显示的已删除空间", exact=True)).to_have_count(0)
            check_surface("workspaces")
            page.get_by_role("link", name="运行任务", exact=True).click()
            expect(page.get_by_text("成功", exact=True)).to_be_visible()
            check_surface("tasks")
            data = admin.request.get(BASE + "/api/v1/platform/tasks?kind=document").json()
            assert data["total"] == 1
            assert set(data["items"][0]) == {"id", "workspace_id", "status", "created_at", "updated_at"}
            page.get_by_label("任务类别").click()
            page.get_by_role("option", name="助手执行").click()
            expect(page.get_by_text("已完成", exact=True)).to_be_visible()
            page.screenshot(path=str(output / "tasks-desktop.png"))
            page.get_by_role("link", name="操作审计", exact=True).click()
            expect(page.get_by_text("浏览器停用验收", exact=True)).to_be_visible()
            expect(page.get_by_text("浏览器恢复验收", exact=True)).to_be_visible()
            audit = admin.request.get(BASE + "/api/v1/platform/audits?page_size=1")
            assert audit.status == 200 and audit.json()["total"] == 2
            assert len(audit.json()["items"]) == 1
            assert audit.headers["cache-control"] == "no-store"
            assert set(audit.json()["items"][0]) == {
                "id",
                "actor_id",
                "target_user_id",
                "action",
                "reason",
                "created_at",
            }
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                box = page.get_by_role("navigation", name="列表分页").bounding_box()
                content = page.locator("main.content").bounding_box()
                assert box and content and 0 <= content["y"] + content["height"] - box["y"] - box["height"] <= 48
                page.screenshot(path=str(output / f"audits-{width}.png"))
            browser.close()
        print("PASS: 真实页面启停、数据库审计、旧会话失效、空间软删除过滤、两类任务、真实审计查询及桌面/手机布局")
    finally:
        with httpx.Client(trust_env=False) as client:
            client.post(BASE + "/__test/finish")


if __name__ == "__main__":
    main()
