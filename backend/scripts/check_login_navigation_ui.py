"""模拟登录、退出、再次登录；验证无需刷新即可操作工作台。"""

from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    """从真实登录表单进入，覆盖跨登录生命周期的布局锁定状态。"""
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        state = {"logged_in": False, "logout_error": False}
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def api(route):
            path = urlsplit(route.request.url).path.split("/api/v1")[-1]
            if path == "/auth/me":
                if not state["logged_in"]:
                    route.fulfill(status=401, json={"detail": "未登录"})
                    return
                data = {"id": "u1", "email": "login-test@example.com"}
            elif path.endswith("/csrf"):
                data = {"csrf_token": "x" * 43}
            elif path == "/auth/login/password":
                state["logged_in"] = True
                data = {"needs_password": False}
            elif path == "/auth/session":
                if state["logout_error"]:
                    route.fulfill(status=503, json={"detail": "暂不可用"})
                    return
                state["logged_in"] = False
                route.fulfill(status=204)
                return
            elif path == "/workspaces":
                data = [
                    {"id": "w1", "name": "登录测试空间", "status": "active", "current_role": "owner", "owner_id": "u1"}
                ]
            elif path.endswith("/products"):
                data = {"items": [], "total": 0}
            else:
                route.abort()
                return
            route.fulfill(json=data)

        def login():
            page.get_by_role("button", name="密码登录", exact=True).click()
            page.get_by_label("邮箱地址", exact=True).fill("login-test@example.com")
            page.get_by_label("登录密码", exact=True).fill("TestOnly123!")
            page.get_by_role("button", name="登录", exact=True).click()
            expect(page.get_by_text("暂无产品", exact=True)).to_be_visible()
            assert not page.locator(".app-shell").evaluate("el => el.inert"), "登录后工作台残留 inert，全部点击被阻止"
            page.get_by_role("button", name="新增产品", exact=True).click()
            expect(page.get_by_role("dialog", name="新增产品", exact=True)).to_be_visible()
            page.keyboard.press("Escape")

        def logout():
            page.locator(".user-menu summary").click()
            page.get_by_role("button", name="退出登录", exact=True).click()

        page.route("**/api/v1/**", api)
        try:
            page.goto("http://localhost:5173/login")
            login()
            logout()
            expect(page.get_by_label("邮箱地址", exact=True)).to_be_visible()
            login()
            state["logout_error"] = True
            logout()
            dialog = page.get_by_role("dialog", name="退出登录", exact=True)
            expect(dialog.get_by_role("alert")).to_contain_text("退出失败")
            assert not page.locator(".app-shell").evaluate("el => el.inert")
            page.keyboard.press("Escape")
            page.get_by_role("button", name="新增产品", exact=True).click()
            expect(page.get_by_role("dialog", name="新增产品", exact=True)).to_be_visible()
            output = Path("test-artifacts/login-navigation")
            output.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(output / "relogin-interactive.png"))
            assert not errors, errors
            print("通过：首次登录、退出后再次登录、退出失败恢复，工作台无需刷新即可点击；接口全部模拟")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
