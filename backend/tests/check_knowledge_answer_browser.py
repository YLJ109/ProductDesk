"""模拟 SSE 检查问答界面，不调用真实后端或模型。"""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main():
    mode = "success"
    pending = []

    def respond(route):
        path = route.request.url.split("/api/v1")[-1].split("?")[0]
        if path.endswith("/ask/stream"):
            assert route.request.headers.get("x-csrf-token") == "a" * 43
            if mode == "hold":
                pending.append(route)
                return
            source = {"id": "p1", "version_id": "v1", "number": 1, "title": "上传说明", "content": "选择 PDF 上传。"}
            events = [("sources", [source]), ("delta", {"text": "点击上传按钮。[1]"})]
            events.append(("error", {"message": "参考资料已变化，请重试"}) if mode == "error" else ("done", {}))
            body = "".join(
                f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n" for event, data in events
            )
            route.fulfill(content_type="text/event-stream", body=body)
            return
        if path == "/auth/me":
            body = {"id": "user", "email": "demo@example.com"}
        elif path == "/auth/csrf":
            body = {"csrf_token": "a" * 43}
        elif path.endswith("/members"):
            body = [{"user_id": "user", "role": "owner"}]
        elif path.endswith("/knowledge-bases"):
            body = [{"id": "kb", "name": "产品知识库"}]
        elif path.endswith("/documents"):
            body = {"items": [], "total": 0, "page": 1, "page_size": 10}
        elif path == "/workspaces":
            body = [{"id": "space", "name": "演示空间", "role": "owner", "status": "active"}]
        else:
            body = []
        route.fulfill(content_type="application/json", body=json.dumps(body))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/api/v1/**", respond)
        base = os.environ.get("UI_TEST_URL", "http://localhost:5173")
        page.goto(f"{base}/w/space/knowledge/kb/documents")
        page.get_by_role("button", name="知识库问答", exact=True).click()
        dialog = page.get_by_role("dialog", name="知识库问答", exact=True)
        question = dialog.get_by_role("textbox", name="问题")
        question.fill("如何上传文档？")
        dialog.get_by_role("button", name="发送", exact=True).click()
        expect(dialog.get_by_text("回答完成", exact=True)).to_be_visible()
        expect(dialog.locator("article")).to_contain_text("点击上传按钮。[1]")
        dialog.locator("summary").click()
        expect(dialog.get_by_text("选择 PDF 上传。", exact=True)).to_be_visible()
        screenshot = Path(__file__).resolve().parents[1] / "storage" / "test-artifacts" / "knowledge-answer.png"
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot))
        print("通过：问答入口、回答和来源展示")

        mode = "error"
        dialog.get_by_role("button", name="发送", exact=True).click()
        expect(dialog.get_by_role("alert")).to_contain_text("参考资料已变化")
        expect(dialog.locator("article")).to_have_count(0)
        expect(dialog.locator("details")).to_have_count(0)
        print("通过：流错误清除本轮回答和来源")

        mode = "hold"
        dialog.get_by_role("button", name="发送", exact=True).click()
        expect(dialog.get_by_role("button", name="停止生成")).to_be_visible()
        dialog.get_by_role("button", name="停止生成").click()
        expect(dialog.get_by_text("已停止，回答未完成", exact=True)).to_be_visible()
        dialog.get_by_role("button", name="关闭弹窗").click()
        expect(dialog).to_have_count(0)
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="知识库问答", exact=True).click()
        expect(dialog.get_by_role("textbox", name="问题")).to_have_value("")
        bounds = dialog.bounding_box()
        assert bounds and bounds["x"] >= 0 and bounds["x"] + bounds["width"] <= 390
        assert not errors, errors
        print("通过：停止、重开清空、窄屏边界和浏览器无异常")
        browser.close()


if __name__ == "__main__":
    main()
