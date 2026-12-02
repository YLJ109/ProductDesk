"""平台只读页面验收，接口全部模拟。"""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    """覆盖分类、分页、空态、错误、权限和布局。"""
    output = Path("test-artifacts/platform-metadata")
    output.mkdir(parents=True, exist_ok=True)
    state = {"status": 200}
    requests = []

    def handle(route):
        url = urlsplit(route.request.url)
        path = url.path.removeprefix("/api/v1")
        query = parse_qs(url.query)
        status, data = 200, {}
        if path == "/auth/me":
            data = {"id": "admin", "email": "admin@example.com", "is_platform_admin": True}
        elif path == "/workspaces":
            data = []
        elif path.startswith("/platform/"):
            requests.append((path, query))
            status = state["status"]
            if status != 200:
                data = {"detail": "加载失败"}
            else:
                row = {
                    "id": "11111111-1111-4111-8111-111111111111",
                    "name": "客户支持空间",
                    "owner_id": "22222222-2222-4222-8222-222222222222",
                    "workspace_id": "33333333-3333-4333-8333-333333333333",
                    "status": "active" if path.endswith("workspaces") else "running",
                    "created_at": "2026-12-02T02:00:00Z",
                    "updated_at": "2026-12-02T03:00:00Z",
                }
                kind = query.get("kind", ["document"])[0]
                data = {"items": [] if kind == "agent" else [row], "total": 0 if kind == "agent" else 21, "kind": kind}
        route.fulfill(status=status, json=data)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.route("**/api/v1/**", handle)
        page.goto("http://localhost:5173/platform/workspaces")
        expect(page.get_by_text("客户支持空间", exact=True)).to_be_visible()
        page.get_by_role("button", name="下一页").click()
        expect(page.get_by_role("button", name="上一页")).to_be_enabled()
        assert requests[-1][1]["page"] == ["2"]
        page.get_by_role("link", name="运行任务", exact=True).click()
        expect(page.get_by_text("执行中", exact=True)).to_be_visible()
        assert requests[-1][1]["page"] == ["1"]
        page.get_by_label("任务类别").click()
        page.get_by_role("option", name="助手执行").click()
        expect(page.get_by_text("暂无助手执行任务", exact=True)).to_be_visible()
        expect(page.get_by_role("listbox")).not_to_be_visible()
        assert requests[-1][1]["kind"] == ["agent"]
        for width in (1440, 1024, 390):
            page.set_viewport_size({"width": width, "height": 900})
            page.get_by_role("link", name="空间", exact=True).click()
            expect(page.get_by_text("客户支持空间", exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            box = page.get_by_role("navigation", name="列表分页").bounding_box()
            content = page.locator("main.content").bounding_box()
            assert box and content and 0 <= content["y"] + content["height"] - box["y"] - box["height"] <= 48, box
            page.screenshot(path=str(output / f"spaces-{width}.png"))
        state["status"] = 500
        page.get_by_role("button", name="刷新", exact=True).click()
        expect(page.get_by_role("alert")).to_be_visible()
        expect(page.get_by_text("客户支持空间", exact=True)).to_have_count(0)
        state["status"] = 403
        page.get_by_role("button", name="重试", exact=True).click()
        expect(page.get_by_text("此页面仅限平台管理员访问。", exact=True)).to_be_visible()
        expect(page.locator("table")).to_have_count(0)
        browser.close()
    print("PASS: 平台空间/任务切换、分页重置、空态、错误清理、403拒绝及桌面/手机布局（模拟接口）")


if __name__ == "__main__":
    main()
