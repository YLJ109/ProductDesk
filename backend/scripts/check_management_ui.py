"""管理闭环浏览器模拟验收，接口全模拟，不调用真实业务服务。"""

import argparse
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright


def main():
    """覆盖两类聊天、文档、知识库、成员邀请及售后处理入口。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:5173")
    args = parser.parse_args()
    output = Path("test-artifacts/management-ui")
    output.mkdir(parents=True, exist_ok=True)
    state = {
        "avatar": None,
        "name": "演示空间",
        "title": "旧对话",
        "display": None,
        "document": True,
        "base": True,
        "invite_revoked": False,
        "ticket_status": "open",
        "version": 1,
        "deleted": set(),
        "space_deleted": False,
        "many_members": False,
        "challenges": 0,
        "verified": False,
        "long_ticket": False,
        "ticket_activities": [
            {
                "id": "activity-1",
                "status": "open",
                "note": "已收到设备无法开机的反馈，待检查电源连接。",
                "created_at": "2026-12-01T00:00:00Z",
            }
        ],
    }
    source = Path(__file__).resolve().parents[2] / "frontend" / "src"
    for component in source.rglob("*.vue"):
        code = component.read_text(encoding="utf-8")
        assert code.count("<style") <= 1, component
        if "<dialog" in code:
            assert component.name == "AppDialog.vue", component
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))

        def api(route):
            url = urlsplit(route.request.url)
            path, method = url.path.split("/api/v1")[-1], route.request.method
            body = (
                route.request.post_data_json
                if "application/json" in route.request.headers.get("content-type", "") and route.request.post_data
                else {}
            )
            if method not in ("GET", "HEAD"):
                assert route.request.headers.get("x-csrf-token") == "x" * 43
            if path == "/client-config":
                data = {"chat_input_max_chars": 2000}
            elif path == "/auth/me":
                data = {"id": "u1", "email": "owner@example.com", "avatar_url": state["avatar"]}
            elif path == "/auth/me/avatar":
                state["avatar"] = (
                    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9X8AAAAASUVORK5CYII="
                    if method == "PUT"
                    else None
                )
                data = {"id": "u1", "email": "owner@example.com", "avatar_url": state["avatar"]}
            elif path == "/auth/login/password":
                route.fulfill(status=403, json={"detail": {"code": "human_verification_required"}})
                return
            elif path == "/auth/human/challenge":
                state["challenges"] += 1
                picture = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='320' height='160'%3E%3Crect width='320' height='160' fill='%23dce3ee'/%3E%3C/svg%3E"
                data = {
                    "challenge_id": "mock-puzzle",
                    "background_image": picture,
                    "piece_image": picture,
                    "image_width": 320,
                    "image_height": 160,
                    "piece_width": 48,
                    "piece_top": 30,
                    "expires_in": 120,
                }
            elif path == "/auth/human/verify":
                assert body["challenge_id"] == "mock-puzzle" and body["distance"] > 0
                state["verified"] = True
                data = {"verification_token": "mock-once", "expires_in": 120}
            elif path in ("/auth/csrf", "/auth/prelogin/csrf"):
                data = {"csrf_token": "x" * 43}
            elif path == "/workspaces":
                data = (
                    [{"id": "w1", "name": state["name"], "owner_id": "u1", "status": "active", "current_role": "owner"}]
                    if not state["space_deleted"]
                    else []
                )
            elif path.endswith("/products/p1/support-info"):
                data = {
                    "bases": [{"id": "kb1", "name": "产品说明", "visibility": "workspace"}],
                    "documents": [],
                    "document_total": 0,
                    "tickets": [],
                    "ticket_total": 0,
                }
            elif path.endswith("/products/p1"):
                data = {
                    "id": "p1",
                    "sku": "PD-TEST",
                    "name": "售后设备产品",
                    "description": "用于布局检查的型号与规格说明",
                    "status": "active",
                    "version": 1,
                }
            elif path.endswith("/products"):
                data = {"items": [], "total": 0, "page": 1, "page_size": 10}
            elif path == "/workspaces/w1" and method == "DELETE":
                state["space_deleted"] = True
                route.fulfill(status=204)
                return
            elif path.endswith("/members"):
                data = [
                    {"user_id": "u1", "email": "owner@example.com", "role": "owner"},
                    {"user_id": "m1", "email": "member@example.com", "role": "member"},
                ]
                if state["many_members"]:
                    data += [
                        {"user_id": f"m{index}", "email": f"member{index}@example.com", "role": "member"}
                        for index in range(2, 37)
                    ]
            elif path == "/workspaces/w1" and method == "PATCH":
                state["name"] = body["name"]
                data = {}
            elif path.endswith("/invitations"):
                data = {
                    "items": [
                        {
                            "id": "i1",
                            "email": "friend@example.com",
                            "role": "member",
                            "accepted_at": None,
                            "revoked_at": "2026-12-01T00:00:00Z" if state["invite_revoked"] else None,
                            "expires_at": "2099-01-01T00:00:00Z",
                        }
                    ],
                    "total": 1,
                }
            elif path.endswith("/revoke"):
                state["invite_revoked"] = True
                data = {}
            elif path.endswith("/knowledge-bases"):
                data = (
                    [{"id": "kb1", "name": "产品资料", "visibility": "workspace", "updated_at": "2026-12-01T00:00:00Z"}]
                    if state["base"]
                    else []
                )
            elif path.endswith("/knowledge-bases/kb1") and method == "DELETE":
                state["base"] = False
                route.fulfill(status=204)
                return
            elif path.endswith("/documents"):
                data = {
                    "items": [
                        {
                            "id": "d1",
                            "filename": "original.md",
                            "display_name": state["display"],
                            "size_bytes": 10,
                            "created_at": "2026-12-01T00:00:00Z",
                        }
                    ]
                    if state["document"]
                    else [],
                    "total": int(state["document"]),
                    "page": 1,
                    "page_size": 10,
                }
            elif path.endswith("/documents/d1/versions"):
                data = [{"id": "v1", "status": "published", "created_at": "2026-12-01T00:00:00Z"}]
            elif "/jobs/by-version/" in path:
                data = {"id": "j1", "status": "succeeded", "attempt": 1}
            elif path.endswith("/preview"):
                data = {
                    "content": {
                        "blocks": [
                            {
                                "page_number": 1,
                                "text": "# 产品说明\n\n<table><tr><th>项目</th><th>规则</th></tr><tr><td>保修</td><td>24个月</td></tr></table>\n\n<script>window.badPreview=true</script><img src=x onerror='window.badPreview=true'><iframe src='https://example.com'></iframe>\n\n"
                                + "说明正文。\n\n" * 100,
                            }
                        ]
                    }
                }
            elif path.endswith("/documents/d1"):
                if method == "PATCH":
                    state["display"] = body["name"]
                    data = {}
                else:
                    state["document"] = False
                    route.fulfill(status=204)
                    return
            elif path.endswith("/conversations"):
                cid = "c2" if parse_qs(url.query).get("mode") == ["agent"] else "c1"
                data = {
                    "items": [] if cid in state["deleted"] else [{"id": cid, "title": state["title"]}],
                    "total": 0 if cid in state["deleted"] else 1,
                }
            elif "/conversations/" in path and method in ("PATCH", "DELETE"):
                cid = path.rsplit("/", 1)[-1]
                if method == "DELETE":
                    state["deleted"].add(cid)
                    route.fulfill(status=204)
                    return
                state["title"] = body["title"]
                data = {}
            elif path.endswith("/messages"):
                data = {"items": [], "has_more": False}
            elif "/tickets" in path:
                ticket = {
                    "id": "t1",
                    "subject": "设备无法开机"
                    if not state["long_ticket"]
                    else "跨区域文件同步连接间歇中断的现场排查记录" * 6,
                    "description": "已检查电源"
                    if not state["long_ticket"]
                    else "检查网络连通性、服务运行状态与访问权限。\n" * 12,
                    "status": state["ticket_status"],
                    "version": state["version"],
                    "assigned_to": "m1",
                    "created_by": "u1",
                    "created_at": "2026-12-01T00:00:00Z",
                    "activities": state["ticket_activities"],
                }
                if method == "PATCH":
                    assert body["version"] == state["version"]
                    state["version"] += 1
                    state["ticket_status"] = body["status"]
                    state["ticket_activities"].append(
                        {
                            "id": "activity-2",
                            "status": body["status"],
                            "note": body["note"],
                            "created_at": "2026-12-01T00:10:00Z",
                        }
                    )
                    ticket.update(status=body["status"], version=state["version"])
                data = {"items": [ticket], "total": 1} if path.endswith("/tickets") else ticket
            else:
                raise AssertionError(f"未预期接口：{method} {path}")
            route.fulfill(json=data)

        page.route("**/api/v1/**", api)

        def action(label, operation):
            expect(page.locator(".resource-actions").filter(visible=True).first).to_be_visible()
            menu = page.get_by_label(f"{label}的更多操作", exact=True).filter(visible=True)
            if menu.count():
                menu.click()
            button = page.get_by_role("button", name=f"{operation}{label}", exact=True).filter(visible=True)
            if operation == "重命名" and not menu.count() and not button.count():
                page.get_by_role("button", name=label, exact=True).filter(visible=True).dblclick()
            else:
                button.click()

        def check_layout():
            expect(page.locator(".data-panel td .resource-actions summary")).to_have_count(0)
            assert page.locator(".table-actions-heading").evaluate_all(
                "nodes => nodes.every(node => getComputedStyle(node).textAlign === 'right')"
            )
            assert page.locator("td[data-label='操作']").evaluate_all(
                "nodes => nodes.every(node => getComputedStyle(node).textAlign === 'right')"
            )
            expect(page.get_by_role("status").filter(has_text="加载")).to_have_count(0)
            expect(page.locator(".data-panel .pagination")).to_be_visible()
            geometry = page.evaluate("""() => {
                const content = document.querySelector('main.content');
                const panel = document.querySelector('.data-panel');
                const footer = panel.querySelector('.pagination');
                const style = getComputedStyle(content);
                return { panel: panel.getBoundingClientRect().bottom, footer: footer.getBoundingClientRect().bottom,
                    bottom: content.getBoundingClientRect().bottom - parseFloat(style.paddingBottom),
                    overflow: document.documentElement.scrollWidth > innerWidth };
            }""")
            assert abs(geometry["panel"] - geometry["footer"]) <= 2, geometry
            assert abs(geometry["panel"] - geometry["bottom"]) <= 3, geometry
            assert not geometry["overflow"], geometry

        def confirm():
            button = page.get_by_role("dialog").get_by_role("button", name="确定", exact=True)
            if "primary-danger" in (button.get_attribute("class") or ""):
                # 检查真实计算样式，避免“文字存在但与背景同色”。
                for state in ("normal", "hover", "focus"):
                    if state == "hover":
                        button.hover()
                    elif state == "focus":
                        button.focus()
                    colors = button.evaluate(
                        "node => ({color: getComputedStyle(node).color, background: getComputedStyle(node).backgroundColor})"
                    )
                    assert colors["color"] == "rgb(255, 255, 255)", (state, colors)
                    assert colors["color"] != colors["background"], (state, colors)
            button.click()

        try:
            for mode, cid in (("knowledge", "c1"), ("agent", "c2")):
                state["title"] = "旧对话"
                page.goto(f"{args.url}/chat/{mode}?workspaceId=w1&knowledgeBaseId=kb1&conversationId={cid}")
                expect(page.get_by_role("button", name="旧对话", exact=True)).to_be_visible()
                history_button = page.get_by_role("button", name="旧对话", exact=True)
                history_button.focus()
                history_button.press("F2")
                draft_name = page.get_by_role("textbox", name="重命名旧对话", exact=True)
                draft_name.fill("放弃的修改")
                draft_name.press("Escape")
                expect(history_button).to_be_visible()
                action("旧对话", "重命名")
                name_field = page.get_by_role("dialog", name="重命名").get_by_role("textbox", name="新名称", exact=True)
                name_field.fill("已修改对话")
                name_field.press("Enter")
                expect(page.get_by_role("button", name="已修改对话", exact=True)).to_be_visible()
                page.set_viewport_size({"width": 375, "height": 812})
                page.get_by_role("button", name="历史对话", exact=True).click()
                page.get_by_role("button", name="重命名已修改对话", exact=True).click()
                phone_name = page.get_by_role("textbox", name="重命名已修改对话", exact=True)
                phone_name.fill("手机修改对话")
                phone_name.press("Enter")
                expect(page.get_by_role("button", name="手机修改对话", exact=True)).to_be_visible()
                page.screenshot(path=str(output / f"chat-{mode}-history-mobile.png"))
                action("手机修改对话", "删除")
                confirm()
                expect(page.get_by_role("button", name="手机修改对话", exact=True)).to_have_count(0)
                page.set_viewport_size({"width": 1440, "height": 1000})
            print("通过：两类对话重命名、删除、删除当前对话后切换。")
            page.get_by_label("用户菜单", exact=True).click()
            email = page.locator(".user-menu .email")
            expect(email).to_be_visible()
            previous_url = page.url
            assert page.locator(".user-menu .dropdown").bounding_box()["width"] <= 220
            email.click()
            assert page.url == previous_url
            expect(page.locator(".user-menu .dropdown")).to_be_visible()
            expect(page.locator(".user-menu .email a")).to_have_count(0)
            page.screenshot(path=str(output / "user-menu-desktop.png"))
            expect(page.get_by_role("button", name="个人信息", exact=True)).to_have_count(0)
            page.keyboard.press("Escape")
            print("通过：账户菜单紧凑、邮箱点击不跳转、无重复个人信息入口与 Escape。")
            page.get_by_role("link", name="成员管理", exact=True).click()
            expect(page.get_by_text("member@example.com", exact=True)).to_be_visible()
            expect(page.locator(".management-nav small")).to_have_count(0)
            expect(page.locator(".management-page .tabs")).to_have_count(0)
            check_layout()
            page.screenshot(path=str(output / "members-desktop.png"))
            page.get_by_role("button", name="设为管理员", exact=True).click()
            dialog = page.get_by_role("dialog", name="修改成员角色")
            expect(dialog).to_be_visible()
            expect(page.locator(".data-panel table")).to_be_visible()
            box = dialog.bounding_box()
            assert box["width"] <= 500 and box["height"] < 400
            page.screenshot(path=str(output / "member-role-dialog.png"))
            dialog.get_by_role("button", name="取消", exact=True).click()
            expect(page.get_by_role("dialog")).to_have_count(0)
            page.get_by_role("button", name="移除", exact=True).click()
            expect(page.get_by_role("dialog", name="移除成员")).to_be_visible()
            expect(page.locator(".data-panel table")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_role("dialog")).to_have_count(0)

            page.get_by_role("link", name="邀请成员", exact=True).first.click()
            expect(page.get_by_text("friend@example.com", exact=True)).to_be_visible()
            check_layout()
            page.screenshot(path=str(output / "invitations-desktop.png"))
            page.get_by_role("button", name="撤销", exact=True).click()
            confirm()
            expect(page.get_by_role("cell", name="已撤销", exact=True)).to_be_visible()
            print("通过：聊天空间上下文传递到成员页、邀请页及撤销反馈。")
            page.goto(f"{args.url}/w/w1/knowledge/kb1/documents")
            page.get_by_role("button", name="预览", exact=True).click()
            preview = page.get_by_role("dialog", name="original.md", exact=True)
            expect(preview.get_by_role("cell", name="24个月", exact=True)).to_be_visible()
            expect(preview.locator(".markdown-body script, .markdown-body img, .markdown-body iframe")).to_have_count(0)
            assert not page.evaluate("Boolean(window.badPreview)")
            assert preview.evaluate("n => n.scrollHeight <= n.clientHeight + 1")
            assert preview.locator(".preview-body").evaluate("n => n.scrollHeight > n.clientHeight")
            page.screenshot(path=str(output / "document-preview.png"))
            preview.get_by_role("button", name="关闭弹窗").click()
            action("original.md", "重命名")
            expect(page.get_by_label("新名称", exact=True)).to_have_value("original")
            expect(page.get_by_label("文件类型，不可修改")).to_have_text("MD")
            page.get_by_label("新名称", exact=True).fill("文档显示名")
            confirm()
            expect(page.get_by_text("文档显示名.md", exact=True)).to_be_visible()
            action("文档显示名.md", "删除")
            confirm()
            expect(page.get_by_text("暂无文档", exact=True)).to_be_visible()
            page.goto(f"{args.url}/w/w1/knowledge")
            action("产品资料", "删除")
            confirm()
            expect(page.get_by_text("暂无可见知识库", exact=True)).to_be_visible()
            print("通过：文档改名删除与知识库删除后的空列表。")
            page.goto(f"{args.url}/w/w1/products")
            action("演示空间", "重命名")
            field = page.get_by_label("新名称", exact=True)
            field.fill("新空间名称")
            assert 34 <= field.bounding_box()["height"] <= 38
            assert page.get_by_role("dialog").bounding_box()["width"] <= 500
            page.screenshot(path=str(output / "rename-dialog-desktop.png"))
            confirm()
            expect(page.get_by_role("combobox", name="选择工作空间")).to_contain_text("新空间名称")
            expect(page.get_by_role("link", name="空间设置", exact=True)).to_have_count(0)
            page.screenshot(path=str(output / "workspace-desktop.png"))
            page.goto(f"{args.url}/w/w1/tickets")
            page.get_by_role("button", name="查看详情", exact=True).click()
            page.get_by_role("combobox", name="处理状态", exact=True).click()
            page.get_by_role("option", name="处理中", exact=True).click()
            expect(page.get_by_role("listbox")).to_have_count(0)
            expect(page.get_by_role("combobox", name="处理状态", exact=True)).to_have_attribute(
                "aria-expanded", "false"
            )
            status_select = page.get_by_role("combobox", name="处理状态", exact=True)
            status_select.click()
            page.get_by_role("option", name="处理中", exact=True).click()
            expect(status_select).to_have_attribute("aria-expanded", "false")
            status_select.focus()
            status_select.press("Enter")
            expect(status_select).to_have_attribute("aria-expanded", "true")
            status_select.press("Enter")
            expect(status_select).to_have_attribute("aria-expanded", "false")
            status_select.click()
            status_select.press("Escape")
            expect(status_select).to_have_attribute("aria-expanded", "false")
            page.get_by_label("处理说明", exact=True).fill("   ")
            page.get_by_role("button", name="保存处理", exact=True).click()
            expect(page.get_by_text("变更状态时请填写处理说明", exact=True)).to_be_visible()
            expect(page.get_by_label("处理说明", exact=True)).to_be_focused()
            assert state["version"] == 1
            page.screenshot(path=str(output / "ticket-note-validation.png"))
            page.get_by_label("处理说明", exact=True).fill("已接单检查")
            expect(page.get_by_text("变更状态时请填写处理说明", exact=True)).to_have_count(0)
            page.get_by_role("button", name="保存处理", exact=True).click()
            expect(page.get_by_role("region", name="工单详情").locator(".ticket-title .badge")).to_have_text("处理中")
            assert state["version"] == 2
            expect(page.locator(".activity-timeline li")).to_have_count(2)
            expect(page.locator(".activity-timeline")).to_contain_text("已接单检查")
            workspace_box = page.locator(".ticket-workspace").bounding_box()
            content_box = page.locator("main.content").bounding_box()
            assert workspace_box and content_box and abs(workspace_box["x"] - content_box["x"] - 24) < 2
            page.screenshot(path=str(output / "ticket-workspace-desktop.png"))
            state["long_ticket"] = True
            page.get_by_role("button", name="刷新详情", exact=True).click()
            expect(page.locator(".ticket-title h2")).to_contain_text("跨区域文件同步")
            for width in (1440, 1280, 1024):
                page.set_viewport_size({"width": width, "height": 900})
                title = page.locator(".ticket-title h2").bounding_box()
                badge = page.locator(".ticket-title .badge").bounding_box()
                assert title["x"] + title["width"] <= badge["x"], "长标题与状态重叠"
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.get_by_role("button", name="保存处理", exact=True).scroll_into_view_if_needed()
                expect(page.get_by_role("button", name="保存处理", exact=True)).to_be_in_viewport()
                page.screenshot(path=str(output / f"ticket-long-{width}.png"))
            state["long_ticket"] = False
            page.set_viewport_size({"width": 1440, "height": 1000})
            page.get_by_role("button", name="返回列表", exact=True).click()
            check_layout()
            page.screenshot(path=str(output / "tickets-desktop.png"))
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=str(output / "tickets-mobile.png"))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            for tab in ("members", "invitations"):
                page.goto(f"{args.url}/w/w1/manage/{tab}")
                expect(page.locator(".data-panel table")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(output / f"{tab}-mobile.png"))
            page.goto(f"{args.url}/w/w1/manage/settings")
            expect(page).to_have_url(f"{args.url}/w/w1/products")
            expect(page.get_by_role("combobox", name="选择工作空间")).to_contain_text("新空间名称")
            page.screenshot(path=str(output / "workspace-mobile.png"))
            expect(
                page.get_by_role("navigation", name="主导航").get_by_role("link").filter(visible=True)
            ).to_have_count(5)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            # 分页位置不是截图猜测：对六类列表逐一测量内容区底边。
            state["base"] = True
            state["document"] = True
            paths = (
                "products",
                "knowledge",
                "knowledge/kb1/documents",
                "manage/members",
                "manage/invitations",
                "tickets",
            )
            for width, height in ((1440, 1000), (375, 812)):
                page.set_viewport_size({"width": width, "height": height})
                for path in paths:
                    page.goto(f"{args.url}/w/w1/{path}")
                    if path == "tickets":
                        expect(page.get_by_role("cell", name="设备无法开机", exact=True)).to_be_visible()
                    elif path == "manage/members":
                        expect(page.get_by_text("member@example.com", exact=True)).to_be_visible()
                    elif path == "manage/invitations":
                        expect(page.get_by_text("friend@example.com", exact=True)).to_be_visible()
                    elif path == "knowledge":
                        expect(page.get_by_role("link", name="产品资料", exact=True)).to_be_visible()
                    elif path.endswith("documents"):
                        expect(page.get_by_text("文档显示名.md", exact=True)).to_be_visible()
                    else:
                        expect(page.get_by_text("暂无产品", exact=True)).to_be_visible()
                    check_layout()
                    expected_padding = "16px" if width <= 640 else "24px"
                    assert (
                        page.locator("main.content").evaluate("el => getComputedStyle(el).paddingLeft")
                        == expected_padding
                    )
                    visible_titles = page.locator("main.content h1:not(.sr-only):visible")
                    assert visible_titles.count() == 0, path
                    for heading in page.locator("th").all():
                        if heading.inner_text().strip() == "操作":
                            assert heading.evaluate("el => getComputedStyle(el).textAlign") == "right"

                    if width == 375:
                        page.screenshot(path=str(output / f"mobile-{path.replace('/', '-')}.png"))
            state["many_members"] = True
            page.set_viewport_size({"width": 1440, "height": 700})
            page.goto(f"{args.url}/w/w1/manage/members")
            expect(page.locator(".pagination")).to_contain_text("共 37 条")
            scroll = page.locator(".data-panel > .table-scroll")
            scroll.evaluate("node => node.scrollTop = node.scrollHeight")
            assert scroll.evaluate("node => node.scrollTop > 0")
            check_layout()
            page.get_by_role("button", name="下一页", exact=True).click()
            expect(page.get_by_text("member10@example.com", exact=True)).to_be_visible()
            page.screenshot(path=str(output / "members-scrolled-desktop.png"))
            state["many_members"] = False
            page.set_viewport_size({"width": 375, "height": 812})
            page.goto(f"{args.url}/me")
            expect(page.locator(".profile-page").get_by_role("link", name="售后工单", exact=True)).to_be_visible()
            page.screenshot(path=str(output / "profile-mobile.png"))
            page.set_viewport_size({"width": 1440, "height": 900})
            expect(page.locator(".profile-page h1")).to_have_count(0)
            page.locator('input[aria-label="选择头像图片"]').set_input_files(
                {"name": "avatar.png", "mimeType": "image/png", "buffer": b"mock-upload"}
            )
            expect(page.get_by_text("头像已保存", exact=True)).to_be_visible()
            expect(page.locator(".profile-avatar img")).to_have_attribute("src", state["avatar"])
            expect(page.locator(".user-menu .user-avatar img")).to_have_attribute("src", state["avatar"])
            page.reload()
            expect(page.locator(".profile-avatar img")).to_have_attribute("src", state["avatar"])
            page.get_by_role("button", name="移除头像", exact=True).click()
            expect(page.get_by_text("已恢复默认头像", exact=True)).to_be_visible()
            expect(page.locator(".profile-avatar img")).to_have_count(0)
            print("通过：头像上传、菜单同步、刷新读回、移除恢复默认（模拟接口）")
            page.screenshot(path=str(output / "profile-desktop.png"))
            for width in (1672, 1280, 1024):
                page.set_viewport_size({"width": width, "height": 900})
                profile = page.locator(".profile-page")
                expect(profile.get_by_role("button", name="退出登录", exact=True)).to_be_in_viewport()
                expect(profile.get_by_role("link", name="重置密码")).to_be_visible()
                main = profile.locator(".profile-main").bounding_box()
                workspace = profile.locator(".workspace-card").bounding_box()
                assert main and workspace and main["x"] + main["width"] <= workspace["x"]
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(output / f"profile-desktop-{width}.png"))
            page.set_viewport_size({"width": 375, "height": 812})
            page.goto(f"{args.url}/w/w1/products")
            action("新空间名称", "重命名")
            field = page.get_by_label("新名称", exact=True)
            expect(field).to_be_focused()
            assert field.bounding_box()["height"] >= 44
            page.screenshot(path=str(output / "rename-dialog-mobile.png"))
            page.keyboard.press("Escape")
            expect(page.get_by_role("dialog")).to_have_count(0)
            page.emulate_media(reduced_motion="reduce")
            page.set_viewport_size({"width": 844, "height": 390})
            page.goto(f"{args.url}/w/w1/manage/members")
            expect(page.locator(".pagination")).to_be_visible()
            page.screenshot(path=str(output / "members-landscape.png"))
            page.set_viewport_size({"width": 375, "height": 812})
            page.goto(f"{args.url}/w/w1/products")
            action("新空间名称", "删除")
            confirm()
            expect(page.get_by_role("dialog", name="创建工作空间")).to_be_visible()
            assert state["space_deleted"]
            for width in (1440, 375):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(f"{args.url}/w/w1/products/p1")
                expect(page.locator(".product-search")).to_be_visible()
                assert page.get_by_role("textbox", name="产品资料问题").get_attribute("maxlength") == "2000"
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(output / f"product-detail-{width}.png"))
                for path, label in (("/forgot-password", "重置密码"), ("/invitations/layout-test", "工作空间邀请")):
                    page.goto(args.url + path)
                    expect(page.get_by_role("heading", name=label, exact=True)).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    page.screenshot(path=str(output / f"{path.split('/')[1]}-{width}.png"))
            page.set_viewport_size({"width": 375, "height": 812})
            page.goto(f"{args.url}/login")
            page.get_by_role("button", name="密码登录", exact=True).click()
            page.get_by_label("邮箱地址", exact=True).fill("test@example.com")
            page.get_by_label("登录密码", exact=True).fill("TestOnly123")
            page.get_by_role("button", name="登录", exact=True).click()
            expect(page.get_by_role("dialog", name="安全验证")).to_be_visible()
            slider = page.get_by_role("slider", name="移动拼图")
            expect(slider).to_be_enabled()
            page.get_by_role("button", name="刷新拼图", exact=True).click()
            expect(slider).to_be_enabled()
            slider.focus()
            slider.press("ArrowRight")
            assert int(slider.get_attribute("aria-valuenow")) > 0
            page.screenshot(path=str(output / "verification-dialog-mobile.png"))
            slider.press("Enter")
            expect(page.get_by_role("dialog", name="安全验证")).to_have_count(0)
            assert state["challenges"] >= 2 and state["verified"]
            assert not errors, errors
            print(
                "通过：六类列表桌面/375px 手机分页贴底、移动列表、统一弹窗尺寸与 Escape、横屏与减少动态效果、我的入口。全部接口模拟。"
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
