"""知识库历史对话浏览器检查；仅模拟接口，不写真实数据。"""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:5173")
    parser.add_argument("--mode", choices=("knowledge", "agent"), default="knowledge")
    args = parser.parse_args()
    history, messages = [], {}
    output = Path(__file__).resolve().parents[1] / "test-artifacts" / "p6-agent"
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def api(route):
            path = urlsplit(route.request.url).path.split("/api/v1")[-1]
            method = route.request.method
            if path == "/auth/me":
                data = {"id": "u1", "email": "learner@example.com"}
            elif path == "/auth/csrf":
                data = {"csrf_token": "x" * 43}
            elif path == "/workspaces":
                data = [{"id": "w1", "name": "产品空间", "status": "active"}]
            elif path.endswith("/knowledge-bases"):
                data = [{"id": "kb1", "name": "产品知识库"}]
            elif path.endswith("/conversations") and method == "POST":
                data = {"id": str(len(history) + 1), "title": "新对话", "mode": route.request.post_data_json["mode"]}
                history.insert(0, data)
                messages[data["id"]] = []
            elif path.endswith("/conversations"):
                selected = [item for item in history if item["mode"] == args.mode]
                data = {"items": selected, "total": len(selected)}
            elif path.endswith("/messages/stream"):
                cid = path.split("/")[-3]
                body = route.request.post_data_json
                rows = messages[cid]
                common = {
                    "request_id": body["request_id"],
                    "created_at": "2026-11-30T00:00:00Z",
                    "updated_at": "2026-11-30T00:00:00Z",
                }
                rows.extend(
                    [
                        {
                            **common,
                            "id": str(len(rows) + 1),
                            "position": len(rows) + 1,
                            "role": "user",
                            "content": body["content"],
                            "status": "completed",
                        },
                        {
                            **common,
                            "id": str(len(rows) + 2),
                            "position": len(rows) + 2,
                            "role": "assistant",
                            "content": "## 已保存回答\n正文支持 **Markdown**。",
                            "status": "completed",
                        },
                    ]
                )
                next(item for item in history if item["id"] == cid)["title"] = body["content"]
                stream = (
                    "event: delta\ndata: " + json.dumps({"text": rows[-1]["content"]}) + "\n\nevent: done\ndata: {}\n\n"
                )
                route.fulfill(content_type="text/event-stream", body=stream)
                return
            elif path.endswith("/messages"):
                if args.mode == "agent":
                    for message in messages[path.split("/")[-2]]:
                        if message["role"] == "assistant" and message["status"] == "completed":
                            message["draft"] = {
                                "id": "draft-1",
                                "product_id": "p1",
                                "product_name": "测试设备",
                                "product_sku": "AIR-01",
                                "subject": "开机故障",
                                "description": "检查电源",
                                "status": "cancelled",
                                "version": 2,
                                "expires_at": "2026-11-29T00:00:00Z",
                            }
                if args.mode == "knowledge":
                    for message in messages[path.split("/")[-2]]:
                        if message["role"] == "assistant" and message["status"] == "completed":
                            message["references"] = [
                                {
                                    "id": "parent1",
                                    "version_id": "v1",
                                    "number": 3,
                                    "title": "上传说明",
                                    "content": "当前有效资料",
                                }
                            ]
                            message["unavailable_sources"] = 1
                data = {"items": messages[path.split("/")[-2]], "has_more": False}
            else:
                route.abort()
                return
            route.fulfill(json=data)

        page.route("**/api/v1/**", api)
        try:
            page.goto(args.url.rstrip("/") + "/chat/" + args.mode)
            question = page.get_by_role("textbox", name="问题", exact=True)
            question.fill("如何上传文档")
            question.press("Enter")
            expect(page.locator(".assistant h2")).to_have_text("已保存回答")
            expect(page.locator(".history-item")).to_have_count(1)
            expect(page).to_have_url(__import__("re").compile("conversationId=1"))
            assert history[0]["mode"] == args.mode
            # 历史空白失败/停止记录隐藏，有部分正文的失败记录继续保留。
            for position, status, content in [(3, "failed", ""), (4, "stopped", ""), (5, "failed", "已生成的部分正文")]:
                messages["1"].append(
                    {
                        "id": str(position),
                        "position": position,
                        "role": "assistant",
                        "content": content,
                        "status": status,
                    }
                )
            page.reload()
            expect(page.locator(".assistant h2")).to_have_text("已保存回答")
            expect(page.locator(".message-row.assistant")).to_have_count(2)
            expect(page.get_by_text("回答未完成", exact=True)).to_have_count(0)
            expect(page.get_by_text("已生成的部分正文", exact=True)).to_be_visible()
            expect(question).to_have_value("")
            if args.mode == "agent":
                expect(page.get_by_role("region", name="售后草稿")).to_contain_text("已取消")
                expect(page.get_by_role("region", name="售后草稿")).to_contain_text("测试设备")
            if args.mode == "knowledge":
                expect(page.get_by_text("部分参考资料已失效或不可访问", exact=True)).to_be_visible()
                page.locator(".sources > summary").click()
                page.locator(".sources > details > summary").click()
                expect(page.locator(".sources")).to_contain_text("[3] 上传说明")
                expect(page.locator(".sources")).to_contain_text("当前有效资料")
            print("通过：新建、流式渲染、历史列表和刷新恢复")
            page.get_by_role("button", name="新建对话", exact=True).click()
            expect(page.locator(".message-row")).to_have_count(0)
            question.fill("第二个问题")
            question.press("Enter")
            expect(page.locator(".history-item")).to_have_count(2)
            page.get_by_role("button", name="如何上传文档", exact=True).click()
            expect(page.locator(".user .message-bubble")).to_have_text("如何上传文档")
            expect(page.locator(".assistant article strong")).to_have_text("Markdown")
            page.screenshot(path=str(output / "history-desktop.png"))
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(output / "history-mobile.png"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            nav = page.get_by_role("navigation", name="主导航")
            expect(nav.get_by_role("link")).to_have_count(5)
            assert nav.inner_text().split() == ["空间", "知识", "问答", "助手", "我的"]
            nav_box = nav.bounding_box()
            composer = page.locator(".composer").bounding_box()
            assert nav_box["y"] > 700 and composer["y"] + composer["height"] <= nav_box["y"]
            plus = page.get_by_role("button", name="新建对话", exact=True)
            expect(plus).to_be_visible()
            assert plus.inner_text() == ""
            nav.get_by_role("link", name="我的", exact=True).click()
            expect(page.get_by_role("heading", name="我的", exact=True)).to_be_visible()
            expect(page.locator(".account")).to_contain_text("learner@example.com")
            expect(page.get_by_role("button", name="退出登录", exact=True)).to_be_visible()
            page.screenshot(path=str(output / "profile-mobile.png"))
            assert not errors, errors
            print("通过：切换历史、Markdown 和窄屏布局；未访问真实后端")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
