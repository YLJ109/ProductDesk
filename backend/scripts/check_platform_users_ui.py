"""平台账号页浏览器验收，所有接口模拟。"""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    """验证管理员导航、确认、冲突和普通用户拒绝。"""
    output = Path("test-artifacts/platform-users")
    output.mkdir(parents=True, exist_ok=True)
    state = {"admin": True, "status": "active", "conflict": False, "patches": 0}

    def handle(route):
        path = route.request.url.split("/api/v1")[-1].split("?")[0]
        data, status = {}, 200
        if path == "/auth/me":
            data = {"id": "admin", "email": "admin@example.com", "is_platform_admin": state["admin"]}
        elif "csrf" in path:
            data = {"csrf_token": "a" * 43}
        elif path == "/workspaces":
            data = []
        elif path == "/platform/users":
            if not state["admin"]:
                status, data = 403, {"detail": "需要平台管理员权限"}
            else:
                data = {
                    "total": 2,
                    "items": [
                        {
                            "id": "admin",
                            "email": "admin@example.com",
                            "status": "active",
                            "is_platform_admin": True,
                            "session_version": 1,
                        },
                        {
                            "id": "user",
                            "email": "support@example.com",
                            "status": state["status"],
                            "is_platform_admin": False,
                            "session_version": 1,
                        },
                    ],
                }
        elif path.endswith("/status"):
            state["patches"] += 1
            assert route.request.post_data_json["reason"] == "人员离职"
            if state["conflict"]:
                status, data = 409, {"detail": "账号信息已变化，请刷新后重试"}
            else:
                state["status"] = route.request.post_data_json["status"]
        else:
            status = 404
        route.fulfill(status=status, json=data)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.route("**/api/v1/**", handle)
        page.goto("http://localhost:5173/platform/users")
        expect(page.get_by_role("link", name="平台管理", exact=True)).to_be_visible()
        expect(page.get_by_text("受保护", exact=True)).to_be_visible()
        page.get_by_role("button", name="停用", exact=True).click()
        page.get_by_role("button", name="取消", exact=True).click()
        assert state["patches"] == 0
        page.get_by_role("button", name="停用", exact=True).click()
        page.get_by_label("操作原因").fill("人员离职")
        page.screenshot(path=str(output / "confirm-desktop.png"))
        page.get_by_role("button", name="确认变更").click()
        expect(page.get_by_role("button", name="启用", exact=True)).to_be_visible()
        state["conflict"] = True
        page.get_by_role("button", name="启用", exact=True).click()
        page.get_by_label("操作原因").fill("人员离职")
        page.get_by_role("button", name="确认变更").click()
        expect(page.get_by_role("button", name="刷新列表", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="确认变更")).to_have_count(0)
        page.get_by_role("button", name="刷新列表", exact=True).click()
        for width in (1440, 1024):
            page.set_viewport_size({"width": width, "height": 900})
            expect(page.get_by_role("navigation", name="列表分页")).to_be_visible()
            box = page.get_by_role("navigation", name="列表分页").bounding_box()
            assert box and 800 < box["y"] + box["height"] <= 900, box
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(path=str(output / f"list-{width}.png"))
        state["admin"] = False
        page.reload()
        expect(page.get_by_role("link", name="平台管理", exact=True)).to_have_count(0)
        expect(page.get_by_text("此页面仅限平台管理员访问。", exact=True)).to_be_visible()
        expect(page.locator("table")).to_have_count(0)
        browser.close()
    print("PASS: 管理员入口、保护账号、取消/提交、冲突刷新、桌面分页位置及普通账号拒绝（模拟接口）")


if __name__ == "__main__":
    main()
