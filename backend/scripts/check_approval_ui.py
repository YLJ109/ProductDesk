"""持久审批界面模拟检查，不创建真实售后单。"""

import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:5173")
    args = parser.parse_args()
    state = {
        "status": "pending",
        "expired": False,
        "fail": False,
        "confirms": 0,
        "cancels": 0,
        "prepares": 0,
        "stream_error": False,
    }
    output = Path(__file__).resolve().parents[1] / "test-artifacts" / "p7-approval"
    output.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def api(route):
            path = urlsplit(route.request.url).path.split("/api/v1")[-1]
            if path == "/auth/me":
                data = {"id": "u1", "email": "learner@example.com"}
            elif path == "/auth/csrf":
                data = {"csrf_token": "x" * 43}
            elif path == "/workspaces":
                data = [{"id": "w1", "name": "产品空间", "status": "active"}]
            elif path.endswith("/knowledge-bases"):
                data = [{"id": "kb1", "name": "产品知识库"}]
            elif path.endswith("/conversations"):
                data = {"items": [{"id": "c1", "mode": "agent", "title": "设备故障"}], "total": 1}
            elif path.endswith("/messages"):
                draft = {
                    "id": "d1",
                    "version": 1,
                    "status": state["status"],
                    "product_id": "p1",
                    "product_name": "测试设备",
                    "product_sku": "AIR-01",
                    "subject": "开机故障",
                    "description": "检查电源后仍无法启动。",
                    "ticket_id": "ticket-001" if state["status"] == "confirmed" else None,
                    "expires_at": "2020-01-01T00:00:00Z" if state["expired"] else "2099-01-01T00:00:00Z",
                }
                data = {
                    "items": [
                        {
                            "role": "assistant",
                            "content": "已整理售后草稿。",
                            "status": "completed",
                            "position": 2,
                            "request_id": "request-1",
                            "draft": draft,
                        }
                    ],
                    "has_more": False,
                }
            elif path.endswith("/messages/stream"):
                request_id = route.request.post_data_json["request_id"]
                draft = {
                    "id": "d1",
                    "version": 1,
                    "status": "draft",
                    "product_id": "p1",
                    "product_name": "测试设备",
                    "product_sku": "AIR-01",
                    "subject": "开机故障",
                    "description": "检查电源后仍无法启动。",
                    "evidence_ids": [],
                    "expires_at": "2099-01-01T00:00:00Z",
                }
                events = [("delta", {"text": "## 流式售后草稿"}), ("draft", draft)]
                if state["stream_error"]:
                    events.append(("approval_error", {"message": "草稿已保存，审批准备失败，可刷新后重试。"}))
                else:
                    events.append(
                        (
                            "approval",
                            {
                                "id": "run-1",
                                "conversation_id": "c1",
                                "request_id": request_id,
                                "status": "waiting",
                                "ticket_draft_id": "d1",
                                "draft_version": 1,
                            },
                        )
                    )
                events.append(("done", {"request_id": request_id}))
                body = "".join(f"event: {name}\ndata: {json.dumps(value)}\n\n" for name, value in events)
                route.fulfill(content_type="text/event-stream", body=body)
                return
            elif path.endswith("/approval"):
                state["prepares"] += 1
                assert set(route.request.post_data_json) == {"request_id"}
                assert route.request.post_data_json["request_id"]
                data = {
                    "id": "run-1",
                    "conversation_id": "c1",
                    "request_id": "request-1",
                    "status": "waiting",
                    "ticket_draft_id": "d1",
                    "draft_version": 1,
                }
            elif path.endswith("/runs/run-1/resume"):
                body = route.request.post_data_json
                assert body["draft_version"] == 1
                assert route.request.headers["x-csrf-token"] == "x" * 43
                decision = body["decision"]
                if decision == "confirm":
                    state["confirms"] += 1
                    if state["fail"]:
                        route.fulfill(status=409, json={"detail": "草稿版本已变化，请刷新后重新确认"})
                        return
                    state["status"] = "confirmed"
                else:
                    assert decision == "cancel"
                    state["cancels"] += 1
                    state["status"] = "cancelled"
                data = {
                    "run": {
                        "id": "run-1",
                        "conversation_id": "c1",
                        "request_id": "request-1",
                        "status": "completed" if decision == "confirm" else "cancelled",
                        "ticket_draft_id": "d1",
                        "draft_version": 1,
                    },
                    "ticket": {"id": "ticket-001"} if decision == "confirm" else None,
                }
            else:
                route.abort()
                return
            route.fulfill(json=data)

        page.route("**/api/v1/**", api)
        try:
            url = args.url.rstrip("/") + "/chat/agent?workspaceId=w1&knowledgeBaseId=kb1&conversationId=c1"
            page.goto(url)
            confirm = page.get_by_role("button", name="确认建单", exact=True)
            expect(confirm).to_be_enabled()
            confirm.evaluate("button => { button.click(); button.click(); }")
            expect(page.get_by_text("售后单已创建", exact=False).last).to_contain_text("ticket-001")
            assert state["confirms"] == 1, "重复点击发出了多个请求"
            expect(confirm).to_have_count(0)
            page.reload()
            expect(page.get_by_text("售后单已创建", exact=False).last).to_contain_text("ticket-001")
            assert state["confirms"] == 1, "刷新历史不应再次确认建单"
            print("通过：确认建单、按消息找回执行、恢复请求含决定与版本及CSRF、防重复点击、刷新恢复售后单编号")

            state.update(status="pending", fail=True)
            page.reload()
            confirm.click()
            expect(page.get_by_role("alert").last).to_contain_text("草稿版本已变化")
            state["status"] = "cancelled"
            page.get_by_role("button", name="刷新状态", exact=True).click()
            expect(page.locator(".draft header")).to_contain_text("已取消")
            expect(confirm).to_have_count(0)

            state.update(status="pending", fail=False)
            page.reload()
            page.get_by_role("button", name="取消草稿", exact=True).last.click()
            expect(page.locator(".draft header")).to_contain_text("已取消")
            assert state["cancels"] == 1
            print("通过：冲突提示、刷新最新状态和取消草稿")

            state.update(status="pending", expired=True)
            page.reload()
            expect(confirm).to_be_disabled()
            expect(page.get_by_role("button", name="取消草稿", exact=True)).to_be_disabled()
            state.update(status="cancelled", expired=False, stream_error=False)
            page.reload()
            question = page.get_by_role("textbox", name="问题", exact=True)
            question.fill("请整理售后草稿")
            question.press("Enter")
            expect(page.locator(".assistant h2")).to_have_text("流式售后草稿")
            expect(confirm).to_be_enabled()
            prepares = state["prepares"]
            confirm.click()
            expect(page.get_by_text("售后单已创建", exact=False).last).to_contain_text("ticket-001")
            assert state["prepares"] == prepares, "流里已有执行编号，不应再次准备"
            print("通过：SSE 正文和草稿渲染、approval 编号直接用于恢复")

            state.update(status="cancelled", stream_error=True)
            page.reload()
            question.fill("再次整理售后草稿")
            question.press("Enter")
            expect(page.get_by_role("alert").last).to_contain_text("审批准备失败")
            expect(page.locator(".assistant h2")).to_have_text("流式售后草稿")
            expect(confirm).to_be_enabled()
            page.get_by_role("button", name="取消草稿", exact=True).last.click()
            expect(page.locator(".draft header").last).to_contain_text("已取消")
            assert state["prepares"] == prepares + 1, "准备失败应允许按原消息补齐"
            print("通过：approval_error 保留完成正文和草稿，允许补齐后取消")
            page.screenshot(path=str(output / "ticket-actions-desktop.png"))
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(output / "ticket-actions-mobile.png"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not errors, errors
            print("通过：过期禁止确认与取消、窄屏不溢出；所有接口均模拟")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
