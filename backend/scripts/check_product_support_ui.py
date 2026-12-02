"""产品详情、按产品检索与引用定位桌面检查，接口全部模拟。"""

import argparse
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:5173")
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        long_content = False
        page.on("pageerror", lambda error: errors.append(str(error)))

        def api(route):
            path = urlsplit(route.request.url).path.split("/api/v1")[-1]
            if path == "/auth/me":
                data = {"id": "u1", "email": "learner@example.com"}
            elif path == "/auth/csrf":
                data = {"csrf_token": "x" * 43}
            elif path == "/workspaces":
                data = [{"id": "w1", "name": "支持团队", "status": "active", "current_role": "admin"}]
            elif path.endswith("/products/p1"):
                data = {
                    "id": "p1",
                    "name": "跨区域企业网络连接设备与故障排查产品" * 5 if long_content else "A3 网络设备",
                    "sku": "A3",
                    "description": "用于企业网络连接",
                    "status": "active",
                    "version": 1,
                }
            elif path.endswith("/support-info"):
                data = {
                    "bases": [{"id": "kb1", "name": "产品手册"}],
                    "documents": [
                        {
                            "id": "d1",
                            "workspace_id": "w1",
                            "knowledge_base_id": "kb1",
                            "product_id": "p1",
                            "filename": "跨区域企业网络连接与现场故障排查说明" * 8 + ".md"
                            if long_content
                            else "A3说明书.md",
                            "active_version_id": "v1",
                        }
                    ],
                    "document_total": 1,
                    "tickets": [],
                    "ticket_total": 0,
                }
            elif path.endswith("/search"):
                assert route.request.post_data_json["product_id"] == "p1"
                assert route.request.post_data_json["query"] == "如何连接网络"
                data = [{"id": "s1", "version_id": "v1", "title": "网络设置", "content": "使用网线连接路由器。"}]
            elif "/sources/" in path:
                assert "version_id=v1" in route.request.url
                data = {
                    "filename": "A3说明书.md",
                    "document_id": "d1",
                    "version_id": "v1",
                    "parent_id": "s1",
                    "sections": [
                        {"id": "s0", "title": "准备", "content": "检查设备供电。"},
                        {"id": "s1", "title": "网络设置", "content": "使用网线连接路由器。"},
                    ],
                }
            else:
                route.abort()
                return
            route.fulfill(json=data)

        page.route("**/api/v1/**", api)
        try:
            page.goto(args.url + "/w/w1/products/p1")
            expect(page.get_by_role("heading", name="A3 网络设备", exact=True)).to_be_visible()
            expect(page.get_by_text("A3说明书.md", exact=True)).to_be_visible()
            output = Path(__file__).resolve().parents[1] / "test-artifacts" / "product-support"
            output.mkdir(parents=True, exist_ok=True)
            for width in (1672, 1280, 1024):
                page.set_viewport_size({"width": width, "height": 900})
                expect(page.get_by_role("button", name="关联资料 1", exact=True)).to_be_visible()
                footer = page.locator(".product-detail > .pagination").bounding_box()
                content = page.locator("main.content").bounding_box()
                assert (
                    footer and content and abs(footer["y"] + footer["height"] - content["y"] - content["height"]) < 35
                )
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(output / f"overview-{width}.png"))
            page.get_by_role("button", name="售后记录 0", exact=True).click()
            expect(page.get_by_text("暂无可访问的售后记录", exact=True)).to_be_visible()
            page.get_by_role("button", name="关联资料 1", exact=True).click()
            expect(page.get_by_text("A3说明书.md", exact=True)).to_be_visible()
            expect(page.get_by_role("link", name="咨询此产品")).to_have_attribute(
                "href", "/support?workspaceId=w1&productId=p1"
            )
            page.get_by_role("textbox", name="产品资料问题").fill("如何连接网络")
            page.get_by_role("button", name="查资料", exact=True).click()
            expect(page.get_by_text("使用网线连接路由器。", exact=True)).to_be_visible()
            page.get_by_role("button", name="定位原文").click()
            dialog = page.get_by_role("dialog", name="A3说明书.md")
            expect(dialog).to_be_visible()
            expect(dialog.locator('[aria-current="true"]')).to_contain_text("使用网线连接路由器。")
            expect(dialog.get_by_text("检查设备供电。", exact=True)).to_be_visible()
            output = Path(__file__).resolve().parents[1] / "test-artifacts" / "product-support"
            output.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(output / "source-desktop.png"))
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            page.screenshot(path=str(output / "detail-desktop.png"))
            long_content = True
            page.reload()
            expect(page.locator(".product-title h1")).to_contain_text("跨区域")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            title = page.locator(".product-title h1").bounding_box()
            consult = page.get_by_role("link", name="咨询此产品").bounding_box()
            assert title and consult and title["x"] + title["width"] < consult["x"]
            page.get_by_role("link", name="返回产品").focus()
            page.keyboard.press("Tab")
            expect(page.get_by_role("button", name="刷新", exact=True)).to_be_focused()
            assert page.get_by_role("button", name="刷新", exact=True).evaluate(
                "el => getComputedStyle(el).outlineStyle !== 'none'"
            )
            page.screenshot(path=str(output / "long-content-desktop.png"))
            assert not errors, errors
            print("通过：产品详情、关联资料、限定产品请求、引用原文与相邻正文；所有接口模拟，仅桌面")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
