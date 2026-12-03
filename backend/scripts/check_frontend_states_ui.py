"""桌面前端请求乱序、错误恢复与权限状态检查；全部接口模拟。"""

import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("TEST_BASE_URL", "http://localhost:5173").rstrip("/")


def main():
    """主动延迟旧请求，验证界面最终仍对应最后一次操作。"""
    output = Path("test-artifacts/frontend-completion")
    output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=os.environ.get("TEST_BROWSER_CHANNEL", "msedge") or None)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        pending = []
        state = {"hold_filter": False, "hold_detail": False, "fail_tickets": False, "role": "owner"}
        state.update(hold_invites=False, hold_dialog=False, hold_history=False)
        state.update(empty=False, fail_path="", stopped=False)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def ticket(identifier, subject, status="open"):
            return {
                "id": identifier,
                "subject": subject,
                "description": "检查连接并记录实际排查结果。",
                "status": status,
                "version": 1,
                "assigned_to": None,
                "created_at": "2026-12-01T00:00:00Z",
                "activities": [],
            }

        def api(route):
            url = urlsplit(route.request.url)
            path = url.path.split("/api/v1")[-1]
            query = parse_qs(url.query)
            if state["fail_path"] and path.endswith(state["fail_path"]):
                route.fulfill(status=503, json={"detail": "模拟临时服务失败"})
                return
            if path == "/client-config":
                data = {"chat_input_max_chars": 2000}
            elif path == "/auth/me":
                data = {"id": "u1", "email": "operator@example.com"}
            elif path == "/auth/csrf":
                data = {"csrf_token": "x" * 43}
            elif path == "/workspaces":
                data = [
                    {
                        "id": "w1",
                        "name": "售后支持",
                        "owner_id": "u1",
                        "status": "active",
                        "current_role": state["role"],
                    }
                ]
            elif path.endswith("/members"):
                data = [{"user_id": "u1", "email": "operator@example.com", "role": state["role"]}]
            elif path.endswith("/invitations"):
                target = query.get("page", ["1"])[0]
                if state["hold_invites"] and target == "1":
                    pending.append(route)
                    return
                data = {
                    "items": [
                        {
                            "id": "i1",
                            "email": f"page{target}@example.com",
                            "role": "member",
                            "expires_at": "2099-01-01T00:00:00Z",
                        }
                    ],
                    "total": 21,
                }
            elif path.endswith("/knowledge-bases"):
                data = (
                    []
                    if state["empty"]
                    else [
                        {
                            "id": "kb1",
                            "name": "产品知识库",
                            "visibility": "workspace",
                            "updated_at": "2026-12-01T00:00:00Z",
                        }
                    ]
                )
            elif path.endswith("/products"):
                data = {
                    "items": []
                    if state["empty"]
                    else [
                        {
                            "id": "p1",
                            "name": "企业网络设备",
                            "sku": "NET-01",
                            "description": "部署与现场维护资料",
                            "status": "active",
                            "version": 1,
                        }
                    ],
                    "total": 0 if state["empty"] else 1,
                }
            elif path.endswith("/documents"):
                data = {
                    "items": []
                    if state["empty"]
                    else [
                        {
                            "id": "d1",
                            "filename": "企业网络现场排查指南.md",
                            "knowledge_base_id": "kb1",
                            "size_bytes": 2048,
                            "created_at": "2026-12-01T00:00:00Z",
                            "status": "published",
                            "active_version_id": "v1",
                        }
                    ],
                    "total": 0 if state["empty"] else 1,
                    "page": 1,
                    "page_size": 10,
                }
            elif path.endswith("/knowledge-bases/kb1") and route.request.method == "PATCH":
                if state["hold_dialog"]:
                    pending.append(route)
                    return
                data = {"id": "kb1", "name": "产品知识库"}
            elif path.endswith("/conversations"):
                data = {"items": [{"id": "c1", "title": "最近会话"}, {"id": "c2", "title": "较早会话"}], "total": 2}
            elif path.endswith("/messages"):
                if state["hold_history"] and "/c2/" in path:
                    pending.append(route)
                    return
                data = {
                    "items": [{"position": 1, "role": "assistant", "content": "当前会话回答", "status": "completed"}],
                    "has_more": False,
                }
                if state["stopped"]:
                    data["items"] = [
                        {"position": 1, "role": "assistant", "content": "已收到的部分回答", "status": "stopped"}
                    ]
            elif path.endswith("/tickets"):
                if state["fail_tickets"]:
                    route.fulfill(status=503, json={"detail": "暂时无法读取工单"})
                    return
                status = query.get("status", [""])[0]
                if state["hold_filter"] and status == "open":
                    pending.append(route)
                    return
                data = {
                    "items": [ticket("t1", "第一张工单"), ticket("t2", "第二张工单")]
                    if not status
                    else [ticket("t3", "新筛选结果", status)],
                    "total": 2 if not status else 1,
                }
            elif path.endswith("/tickets/t1"):
                if state["hold_detail"]:
                    pending.append(route)
                    return
                data = ticket("t1", "第一张工单")
            elif path.endswith("/tickets/t2"):
                if route.request.method == "DELETE":
                    state["fail_tickets"] = True
                    route.fulfill(status=204)
                    return
                data = ticket("t2", "第二张工单")
            elif path.endswith("/tickets/t3"):
                data = ticket("t3", "新筛选结果", "closed")
            else:
                route.abort()
                return
            route.fulfill(json=data)

        page.route("**/api/v1/**", api)
        try:
            page.goto(BASE + "/w/w1/tickets")
            expect(page.get_by_text("第一张工单", exact=True)).to_be_visible()
            state["hold_filter"] = True
            selector = page.get_by_role("combobox", name="工单状态", exact=True)
            selector.click()
            page.get_by_role("option", name="待处理", exact=True).click()
            page.wait_for_timeout(100)
            assert len(pending) == 1
            selector.click()
            page.get_by_role("option", name="已关闭", exact=True).click()
            expect(page.get_by_text("新筛选结果", exact=True)).to_be_visible()
            pending.pop().fulfill(json={"items": [ticket("t1", "旧筛选结果")], "total": 1})
            page.wait_for_timeout(150)
            expect(page.get_by_text("新筛选结果", exact=True)).to_be_visible()
            print("通过：工单筛选乱序响应不覆盖最新结果")

            state["hold_filter"] = False
            page.reload()
            expect(page.get_by_text("第一张工单", exact=True)).to_be_visible()
            state["hold_detail"] = True
            page.get_by_role("row").filter(has_text="第一张工单").get_by_role("button", name="查看详情").click()
            page.wait_for_timeout(100)
            assert len(pending) == 1
            expect(
                page.get_by_role("row").filter(has_text="第二张工单").get_by_role("button", name="查看详情")
            ).to_be_disabled()
            pending.pop().fulfill(json=ticket("t1", "第一张工单"))
            expect(page.locator(".ticket-title h2")).to_have_text("第一张工单")
            page.get_by_role("button", name="返回列表", exact=True).click()
            page.get_by_role("row").filter(has_text="第二张工单").get_by_role("button", name="查看详情").click()
            expect(page.locator(".ticket-title h2")).to_have_text("第二张工单")
            print("通过：详情加载期间锁定切换，完成后可打开另一张工单")

            state["fail_tickets"] = True
            page.goto(BASE + "/w/w1/tickets")
            expect(page.get_by_role("alert")).to_contain_text("暂时无法读取工单")
            state["fail_tickets"] = False
            page.get_by_role("alert").get_by_role("button", name="重试", exact=True).click()
            expect(page.get_by_text("第二张工单", exact=True)).to_be_visible()
            page.get_by_role("row").filter(has_text="第二张工单").get_by_role("button", name="查看详情").click()
            page.get_by_role("button", name="删除第二张工单", exact=True).click()
            page.get_by_role("dialog").get_by_role("button", name="确定", exact=True).click()
            expect(page.get_by_role("alert")).to_contain_text("暂时无法读取工单")
            state["fail_tickets"] = False
            page.get_by_role("alert").get_by_role("button", name="重试", exact=True).click()
            expect(page.get_by_text("第二张工单", exact=True)).to_be_visible()
            expect(page.get_by_role("region", name="工单详情")).to_have_count(0)
            state["role"] = "member"
            page.reload()
            page.get_by_role("row").filter(has_text="第二张工单").get_by_role("button", name="查看详情").click()
            expect(page.get_by_text("当前工单为只读", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="保存处理", exact=True)).to_have_count(0)
            page.screenshot(path=str(output / "ticket-readonly.png"))
            print("通过：列表失败可重试、非负责人无处理入口")
            state["role"] = "owner"
            page.goto(BASE + "/w/w1/manage/invitations")
            expect(page.get_by_text("page1@example.com", exact=True)).to_be_visible()
            state["hold_invites"] = True
            page.get_by_role("button", name="刷新管理数据").click()
            expect(page.get_by_role("status")).to_contain_text("正在读取邀请")
            page.get_by_role("button", name="下一页", exact=True).click()
            expect(page.get_by_text("page2@example.com", exact=True)).to_be_visible()
            pending.pop().fulfill(
                json={
                    "items": [
                        {
                            "id": "old",
                            "email": "old@example.com",
                            "role": "member",
                            "expires_at": "2099-01-01T00:00:00Z",
                        }
                    ],
                    "total": 21,
                }
            )
            page.wait_for_timeout(150)
            expect(page.get_by_text("page2@example.com", exact=True)).to_be_visible()
            print("通过：邀请乱序响应与加载状态")

            page.goto(BASE + "/w/w1/knowledge")
            trigger = page.get_by_role("button", name="重命名产品知识库", exact=True)
            trigger.click()
            dialog = page.get_by_role("dialog", name="重命名", exact=True)
            field = dialog.get_by_role("textbox", name="新名称", exact=True)
            field.fill("更新名称")
            state["hold_dialog"] = True
            dialog.get_by_role("button", name="确定", exact=True).click()
            expect(dialog).to_have_attribute("aria-busy", "true")
            page.keyboard.press("Escape")
            expect(dialog).to_be_visible()
            expect(dialog.get_by_role("button", name="关闭弹窗")).to_be_disabled()
            for _ in range(100):
                if pending:
                    break
                page.wait_for_timeout(50)
            assert pending, "重命名请求未到达拦截器"
            pending.pop().fulfill(status=409, json={"detail": "名称已被占用"})
            expect(dialog.get_by_role("alert")).to_contain_text("名称已被占用")
            page.keyboard.press("Escape")
            expect(dialog).to_be_hidden()
            expect(trigger).to_be_focused()
            print("通过：弹窗提交忙态不可误关、失败反馈和焦点恢复")

            page.goto(BASE + "/support?workspaceId=w1&knowledgeBaseId=kb1")
            expect(page.locator(".assistant article")).to_contain_text("当前会话回答")
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 900})
                expect(page.locator(".assistant article")).to_contain_text("当前会话回答")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(output / f"chat-session-{width}.png"))
            page.set_viewport_size({"width": 1440, "height": 900})
            state["hold_history"] = True
            page.get_by_role("button", name="较早会话", exact=True).click()
            expect(page.get_by_role("status")).to_contain_text("正在读取消息")
            page.get_by_role("button", name="最近会话", exact=True).click()
            expect(page.locator(".assistant article")).to_contain_text("当前会话回答")
            pending.pop().fulfill(
                json={
                    "items": [
                        {"position": 1, "role": "assistant", "content": "不应出现的旧回答", "status": "completed"}
                    ],
                    "has_more": False,
                }
            )
            page.wait_for_timeout(150)
            expect(page.locator(".assistant article")).not_to_contain_text("不应出现")
            print("通过：切换会话后忽略已取消历史请求")
            page.evaluate("""() => {
                const native = window.fetch.bind(window);
                window.fetch = async (url, options) => {
                    if (!String(url).endsWith('/messages/stream')) return native(url, options);
                    const encoder = new TextEncoder();
                    return new Response(new ReadableStream({start(controller) {
                        controller.enqueue(encoder.encode('event: delta\\ndata: {"text":"已收到的部分回答"}\\n\\n'));
                        options.signal.addEventListener('abort', () => {
                            window.streamStopped = true;
                            controller.error(new DOMException('aborted', 'AbortError'));
                        });
                    }}), {headers: {'Content-Type': 'text/event-stream'}});
                };
            }""")
            question = page.get_by_role("textbox", name="问题", exact=True)
            question.fill("检查停止恢复")
            question.press("Enter")
            expect(page.locator(".assistant article").last).to_have_text("已收到的部分回答")
            question.fill("下一问草稿")
            state["stopped"] = True
            page.get_by_role("button", name="停止回答", exact=True).click()
            page.wait_for_function("window.streamStopped === true")
            expect(page.locator(".assistant article").last).to_have_text("已收到的部分回答")
            expect(page.get_by_role("button", name="发送", exact=True)).to_be_enabled(timeout=5000)
            expect(question).to_have_value("下一问草稿")
            expect(page.locator(".assistant article").last).to_have_text("已收到的部分回答")
            print("通过：停止中止请求、保留部分正文和下一问草稿，并恢复服务端终态")
            cases = [
                ("products", "/w/w1/products", "企业网络设备", "/products"),
                ("knowledge", "/w/w1/knowledge", "产品知识库", "/knowledge-bases"),
                ("documents", "/w/w1/knowledge/kb1/documents", "企业网络现场排查指南.md", "/documents"),
                ("members", "/w/w1/manage/members", "operator@example.com", "/members"),
                ("invitations", "/w/w1/manage/invitations", "page1@example.com", "/invitations"),
                ("tickets", "/w/w1/tickets", "第二张工单", "/tickets"),
            ]
            state.update(hold_invites=False, hold_detail=False)
            for name, path, visible, endpoint in cases:
                state["fail_path"] = endpoint
                page.goto(BASE + path)
                expect(page.get_by_role("alert")).to_contain_text("模拟临时服务失败")
                state["fail_path"] = ""
                page.get_by_role("alert").get_by_role("button", name="重试", exact=True).click()
                expect(page.locator(".data-panel").get_by_text(visible, exact=name != "members")).to_be_visible()
                for width in (1440, 1024):
                    page.set_viewport_size({"width": width, "height": 900})
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    footer = page.locator(".data-panel .pagination").bounding_box()
                    assert footer and 875 <= footer["y"] + footer["height"] <= 882
                    page.screenshot(path=str(output / f"{name}-{width}.png"))
            print("通过：六类列表失败重试、两种桌面宽度与分页贴底")
            state["fail_path"] = "/workspaces"
            page.goto(BASE + "/w/w1/tickets")
            expect(page.get_by_role("alert")).to_contain_text("模拟临时服务失败")
            state["fail_path"] = ""
            page.get_by_role("alert").get_by_role("button", name="重试", exact=True).click()
            expect(page.get_by_role("combobox", name="工单工作空间")).to_contain_text("售后支持")
            expect(page.get_by_text("第二张工单", exact=True)).to_be_visible()
            state["role"] = "member"
            page.goto(BASE + "/w/w1/manage/invitations")
            expect(page.get_by_text("当前角色无法管理邀请，请联系空间管理员。", exact=True)).to_be_visible()
            state.update(role="owner", empty=True)
            for path, text in [
                ("/w/w1/products", "暂无产品"),
                ("/w/w1/knowledge", "暂无可见知识库"),
                ("/w/w1/knowledge/kb1/documents", "暂无文档"),
            ]:
                page.goto(BASE + path)
                expect(page.get_by_text(text, exact=True)).to_be_visible()
            print("通过：初始化失败恢复、邀请权限说明及三类内容空态")
            assert not errors, errors
        finally:
            browser.close()


if __name__ == "__main__":
    main()
