"""验证最近对话、首问标题和切换保留；所有后端接口均模拟。"""

import argparse
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:5173")
    args = parser.parse_args()
    chats = {
        mode: [
            {"id": f"{mode}-latest", "mode": mode, "title": f"{mode}最近问题"},
            {"id": f"{mode}-old", "mode": mode, "title": f"{mode}较早问题"},
        ]
        for mode in ("agent", "knowledge")
    }
    rows = {
        item["id"]: [
            {"role": "user", "content": item["title"], "status": "completed", "position": 1},
            {"role": "assistant", "content": ("段落内容\n\n" * 65) + item["id"], "status": "completed", "position": 2},
        ]
        for items in chats.values()
        for item in items
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def api(route):
            url = urlsplit(route.request.url)
            path = url.path.split("/api/v1")[-1]
            if path == "/auth/me":
                data = {"id": "u1", "email": "learner@example.com"}
            elif path == "/auth/csrf":
                data = {"csrf_token": "x" * 43}
            elif path == "/workspaces":
                data = [
                    {"id": "w1", "name": "产品空间", "status": "active"},
                    {"id": "w2", "name": "空空间", "status": "active"},
                ]
            elif path.endswith("/products/p1"):
                data = {"id": "p1", "name": "A3 网络设备", "sku": "A3"}
            elif path.endswith("/knowledge-bases"):
                data = [] if "/w2/" in path else [{"id": "kb1", "name": "产品知识库"}]
            elif path.endswith("/conversations"):
                if route.request.method == "POST":
                    body = route.request.post_data_json
                    data = {
                        "id": "new-chat",
                        "title": body["title"],
                        "mode": body["mode"],
                        "product_id": body.get("product_id"),
                    }
                    chats[body["mode"]].insert(0, data)
                    rows[data["id"]] = []
                else:
                    mode = parse_qs(url.query)["mode"][0]
                    data = {"items": chats[mode], "total": len(chats[mode])}
            elif path.endswith("/messages"):
                data = {"items": rows[path.split("/")[-2]], "has_more": False}
            elif path.endswith("/messages/stream"):
                route.fulfill(
                    content_type="text/event-stream",
                    body='event: delta\ndata: {"text":"新回答"}\n\nevent: done\ndata: {}\n\n',
                )
                return
            else:
                route.abort()
                return
            route.fulfill(json=data)

        page.route("**/api/v1/**", api)
        try:
            page.goto(args.url.rstrip("/") + "/chat/agent")
            expect(
                page.get_by_role("navigation", name="主导航").get_by_role("link", name="智能助手", exact=True)
            ).to_have_count(1)
            expect(
                page.get_by_role("navigation", name="主导航").get_by_role("link", name="产品", exact=True)
            ).to_be_visible()
            question = page.get_by_role("textbox", name="问题", exact=True)
            expect(page.locator('.history-item[aria-current="true"]')).to_have_attribute("aria-label", "agent最近问题")
            expect(page.locator(".assistant article")).to_contain_text("agent-latest")
            question.fill("助手未发送内容")
            area = page.locator(".message-list")
            area.evaluate("el => {el.scrollTop=140; el.dispatchEvent(new Event('scroll'))}")
            page.get_by_role("link", name="知识问答", exact=True).click()
            expect(page.locator('.history-item[aria-current="true"]')).to_have_attribute(
                "aria-label", "knowledge最近问题"
            )
            question.fill("问答未发送内容")
            page.get_by_role("link", name="综合助手", exact=True).click()
            expect(question).to_have_value("助手未发送内容")
            expect(page.locator(".assistant article")).to_contain_text("agent-latest")
            page.wait_for_function("Math.abs(document.querySelector('.message-list').scrollTop-140)<5")
            page.get_by_role("button", name="agent较早问题", exact=True).click()
            expect(question).to_have_value("")
            page.get_by_role("button", name="agent最近问题", exact=True).click()
            expect(question).to_have_value("助手未发送内容")
            page.wait_for_function("Math.abs(document.querySelector('.message-list').scrollTop-140)<5")
            assert urlsplit(page.url).path == "/support"
            scope = page.get_by_role("combobox", name="工作空间", exact=True)
            scope.click()
            page.get_by_role("option", name="空空间", exact=True).click()
            expect(page.get_by_text("当前空间没有可访问的知识库。", exact=True)).to_be_visible()
            expect(scope).to_be_enabled()
            expect(page.get_by_role("button", name="更多对话", exact=True)).to_have_count(0)
            scope.click()
            page.get_by_role("option", name="产品空间", exact=True).click()
            expect(page.get_by_role("textbox", name="问题", exact=True)).to_be_visible()
            print("通过：空空间保留选择器、清空分页状态并能切回有知识库的空间")
            print("通过：旧助手地址兼容，模式切换使用新地址")
            print("通过：默认最近对话、模式独立、输入草稿与阅读位置恢复")

            page.get_by_role("button", name="开始另一段对话", exact=True).click()
            expect(page.locator(".message-row")).to_have_count(0)
            page.get_by_role("link", name="知识问答", exact=True).click()
            expect(question).to_have_value("问答未发送内容")
            page.get_by_role("link", name="综合助手", exact=True).click()
            expect(page.locator(".message-row")).to_have_count(0)
            question.fill("设备无法开机怎么办")
            question.press("Enter")
            expect(page.get_by_role("button", name="设备无法开机怎么办", exact=True)).to_be_visible()
            expect(page.locator(".assistant article")).to_contain_text("新回答")
            print("通过：新建不自动跳回旧会话，首问即标题")

            # 保持响应流打开，切换到另一个入口后继续投递增量。
            page.evaluate("""() => {
              const native = window.fetch.bind(window);
              window.fetch = async (url, options) => {
                if (!String(url).endsWith('/messages/stream')) return native(url, options);
                const encoder = new TextEncoder();
                const stream = new ReadableStream({start(controller) {
                  window.deliver = text => controller.enqueue(encoder.encode('event: delta\\ndata: '+JSON.stringify({text})+'\\n\\n'));
                  window.finishStream = () => {controller.enqueue(encoder.encode('event: done\\ndata: {}\\n\\n')); controller.close()};
                  options.signal.addEventListener('abort', () => {window.wasAborted=true; controller.error(new DOMException('aborted', 'AbortError'))});
                }});
                return new Response(stream, {headers:{'Content-Type':'text/event-stream'}});
              };
            }""")
            question.fill("继续排查")
            question.press("Enter")
            page.wait_for_function("typeof window.deliver === 'function'")
            page.evaluate("window.deliver('第一段')")
            expect(page.locator(".assistant article").last).to_have_text("第一段")
            page.get_by_role("link", name="知识问答", exact=True).click()
            page.evaluate("window.deliver('第二段')")
            page.get_by_role("link", name="综合助手", exact=True).click()
            expect(page.locator(".assistant article").last).to_have_text("第一段第二段")
            assert not page.evaluate("Boolean(window.wasAborted)")
            page.evaluate("window.finishStream()")
            expect(page.get_by_role("button", name="发送", exact=True)).to_be_visible()
            assert not errors, errors
            output = Path(__file__).resolve().parents[1] / "test-artifacts" / "p6-agent"
            output.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(output / "chat-navigation-desktop.png"))
            page.set_viewport_size({"width": 390, "height": 844})
            expect(page.locator(".topbar")).to_be_hidden()
            expect(
                page.get_by_role("navigation", name="主导航").get_by_role("link", name="售后工单", exact=True)
            ).to_be_visible()
            expect(page.locator(".conversation-list")).to_be_hidden()
            plus = page.get_by_role("button", name="新建对话", exact=True)
            assert plus.bounding_box()["y"] < 140
            assert plus.bounding_box()["height"] >= 44
            nav = page.get_by_role("navigation", name="主导航")
            assert (
                page.locator(".composer").bounding_box()["y"] + page.locator(".composer").bounding_box()["height"]
                <= nav.bounding_box()["y"]
            )
            page.get_by_role("button", name="历史对话", exact=True).click()
            dialog = page.get_by_role("dialog", name="历史对话", exact=True)
            expect(dialog).to_be_visible()
            dialog.get_by_role("button", name="agent较早问题", exact=True).click()
            expect(dialog).to_be_hidden()
            expect(page.locator(".assistant article")).to_contain_text("agent-old")
            page.screenshot(path=str(output / "chat-navigation-mobile.png"))
            page.set_viewport_size({"width": 390, "height": 500})
            expect(page.get_by_role("textbox", name="问题", exact=True)).to_be_visible()
            assert (
                page.locator(".composer").bounding_box()["y"] + page.locator(".composer").bounding_box()["height"]
                <= nav.bounding_box()["y"]
            )
            assert page.locator(".message-list").bounding_box()["height"] > 100
            print("通过：移动端无账号栏、聊天铺满、至少44px加号、历史弹层、缩短视口后输入框不被导航遮挡")
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("link", name="我的", exact=True).click()
            expect(page.locator(".identity")).to_contain_text("learner@example.com")
            expect(page.locator(".header-account")).to_be_hidden()

            page.set_viewport_size({"width": 1440, "height": 1000})
            page.goto(args.url.rstrip("/") + "/support?workspaceId=w1&productId=p1")
            expect(page.locator(".product-scope")).to_contain_text("A3 网络设备")
            expect(page.locator(".message-row")).to_have_count(0)
            question = page.get_by_role("textbox", name="问题", exact=True)
            question.fill("A3 如何联网")
            question.press("Enter")
            expect(page.get_by_role("heading", name="A3 如何联网", exact=True)).to_be_visible()
            assert chats["agent"][0]["product_id"] == "p1"
            page.reload()
            expect(page.locator(".product-scope")).to_contain_text("A3 网络设备")
            page.screenshot(path=str(output / "chat-product-scope-desktop.png"))
            print("通过：从产品范围开启新对话、创建请求带产品编号、刷新后恢复产品范围")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            print("通过：切换时流继续接收、返回后正文完整、窄屏布局；所有接口均模拟")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
