"""紧凑工作界面验收：模拟业务响应，不写数据库、不调用模型。"""

import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def color_contrast(first, second):
    """计算浏览器返回的不透明 RGB 颜色对比度。"""
    values = []
    for color in (first, second):
        channels = [float(value) / 255 for value in re.findall(r"[\d.]+", color)[:3]]
        linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
        values.append(sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722))))
    return (max(values) + 0.05) / (min(values) + 0.05)


def check_control_contrast(page):
    """按浏览器实际颜色验证输入提示及键盘焦点，而非匹配 CSS 字符串。"""
    search = page.get_by_role("textbox", name="筛选当前对话列表")
    search.focus()
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.matches(':focus-visible')")
    result = page.evaluate("""() => {
        const luminance = color => {
            const rgb = color.match(/[\\d.]+/g).slice(0, 3).map(Number).map(v => {
                v /= 255;
                return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
            });
            return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722;
        };
        const contrast = (a, b) => {
            const values = [luminance(a), luminance(b)].sort((x, y) => y - x);
            return (values[0] + 0.05) / (values[1] + 0.05);
        };
        const input = document.querySelector('.composer textarea');
        const composer = getComputedStyle(input.closest('.composer'));
        const hint = getComputedStyle(input, '::placeholder');
        const focus = getComputedStyle(document.activeElement);
        return { placeholder: contrast(hint.color, composer.backgroundColor),
            opacity: Number(hint.opacity), focus: contrast(focus.outlineColor, 'rgb(255,255,255)'),
            width: parseFloat(focus.outlineWidth), style: focus.outlineStyle };
    }""")
    assert result["placeholder"] >= 4.5 and result["opacity"] == 1, result
    assert result["focus"] >= 3 and result["width"] >= 2 and result["style"] == "solid", result
    print(f"通过：输入提示对比度 {result['placeholder']:.2f}:1，键盘焦点 {result['focus']:.2f}:1")


def main():
    output = Path(__file__).resolve().parents[1] / "test-artifacts" / "reference-layout"
    output.mkdir(parents=True, exist_ok=True)
    sources = [
        {"id": f"s{i}", "version_id": "v1", "number": i, "title": title, "content": content}
        for i, (title, content) in enumerate(
            [
                ("PD-G200 产品手册", "网络连接：介绍设备网络接入方式、连接要求及常见连接异常处理方法。"),
                ("设备离线排查指南", "常见故障：汇总设备离线的典型原因与排查步骤，包含网络、心跳、配置及日志分析。"),
                ("固件更新说明", "版本说明：升级前核对设备型号、兼容版本与产品管理员发布的变更记录。"),
            ],
            1,
        )
    ]
    titles = ["设备离线排查", "固件升级操作指南", "保修政策咨询", "接口鉴权异常"]
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page(viewport={"width": 1672, "height": 941})
        errors = []
        history_recovered = False
        denied = False
        role = "owner"
        page.on("pageerror", lambda error: errors.append(str(error)))

        def api(route):
            path = urlsplit(route.request.url).path.split("/api/v1")[-1]
            if path == "/client-config":
                data = {"chat_input_max_chars": 2000}
            elif path == "/auth/me":
                data = {"id": "u1", "email": "support@example.com"}
            elif path == "/auth/csrf":
                data = {"csrf_token": "x" * 43}
            elif path == "/workspaces":
                data = [{"id": "w1", "name": "企业服务空间", "status": "active", "current_role": role}]
            elif path.endswith("/knowledge-bases"):
                data = [{"id": "kb1", "name": "产品文档 · 售后手册"}]
            elif path.endswith("/products/p1"):
                data = {"id": "p1", "name": "PD-G200", "sku": "PD-G200"}
            elif path.endswith("/conversations"):
                data = {
                    "items": [
                        {
                            "id": f"c{i}",
                            "mode": "agent",
                            "title": title,
                            "product_id": "p1",
                            "updated_at": "2026-12-01T06:26:00Z",
                        }
                        for i, title in enumerate(titles)
                    ],
                    "total": 4,
                }
            elif path.endswith("/messages"):
                if "/missing/" in path or ("/unavailable/" in path and not history_recovered):
                    route.fulfill(status=404 if "/missing/" in path else 503, json={"detail": "历史消息暂不可用"})
                    return
                data = {
                    "items": [
                        {
                            "role": "user",
                            "content": "PD-G200 网关频繁离线，应该如何排查？",
                            "status": "completed",
                            "position": 1,
                            "created_at": "2026-12-01T06:26:00Z",
                        },
                        {
                            "role": "assistant",
                            "status": "completed",
                            "position": 2,
                            "created_at": "2026-12-01T06:26:00Z",
                            "request_id": "r1",
                            "references": sources,
                            "execution_trace": {
                                "steps": [
                                    {"sequence": 1, "kind": "routing", "status": "completed", "duration_ms": 130},
                                    {"sequence": 2, "kind": "tool", "status": "completed", "duration_ms": 80},
                                    {"sequence": 3, "kind": "model", "status": "completed", "duration_ms": 1020},
                                ],
                                "total_duration_ms": 1300,
                            },
                            "content": "根据产品资料，建议按以下步骤排查：\n\n### 1. 检查供电与网络连接\n确认供电稳定，检查网络连接与设备指示灯。记录离线发生的时间和环境变化。[1]\n\n### 2. 核对固件版本与心跳配置\n登录设备管理页面，对照当前型号手册核对网络与心跳参数。升级前确认版本兼容性。[2]\n\n### 3. 导出诊断日志并定位异常\n整理系统日志、网络状态及复现步骤，交由技术支持进一步分析。[3]\n\n> **建议处理方案**\n> 先完成网络及配置检查；若仍未恢复，请将日志与排查记录补充到售后工单。",
                            "draft": {
                                "id": "d1",
                                "version": 1,
                                "status": "pending",
                                "product_id": "p1",
                                "product_name": "PD-G200",
                                "product_sku": "PD-G200",
                                "subject": "设备频繁离线",
                                "description": "需补充诊断日志及网络检查结果。",
                                "expires_at": "2099-01-01T00:00:00Z",
                            },
                        },
                    ],
                    "has_more": False,
                }
            elif "/sources/" in path:
                if denied:
                    route.fulfill(status=403, json={"detail": "引用资料已不可访问"})
                    return
                data = {
                    "filename": "PD-G200 产品手册",
                    "version_id": "v1",
                    "document_id": "doc1",
                    "parent_id": "s1",
                    "sections": [{"id": "s1", "title": "网络连接", "content": "核对设备网络状态及排查记录。"}],
                }
            else:
                route.abort()
                return
            route.fulfill(json=data)

        page.route("**/api/v1/**", api)
        page.goto("http://localhost:5173/support?workspaceId=w1&knowledgeBaseId=kb1&conversationId=c0")
        expect(page.locator(".sources > details")).to_have_count(3)
        expect(page.locator(".support-context")).to_have_count(0)
        trace = page.locator(".execution-summary")
        expect(trace).to_have_count(1)
        expect(trace.locator("summary")).to_contain_text("3 步")
        expect(trace.locator("summary")).to_contain_text("1.3 秒")
        footer = page.locator(".answer-footer").filter(has=trace)
        detail_box = trace.locator("summary").bounding_box()
        copy_box = footer.locator(".copy-answer").bounding_box()
        assert (
            detail_box
            and copy_box
            and abs(detail_box["y"] + detail_box["height"] / 2 - copy_box["y"] - copy_box["height"] / 2) < 5
        )
        trace.locator("summary").click()
        expect(trace.locator("li")).to_have_count(3)
        expect(trace).to_contain_text("识别问题")
        trace.locator("li").last.scroll_into_view_if_needed()
        page.screenshot(path=str(output / "execution-expanded.png"), full_page=True)
        trace.locator("summary").click()
        expect(page.locator(".message-list .draft")).to_be_visible()
        expect(page.get_by_role("button", name="确认建单", exact=True)).to_have_count(1)
        assert page.locator(".topbar").bounding_box()["height"] == 54
        assert page.locator(".sidebar").bounding_box()["width"] == 200
        assert page.locator(".conversation-header").bounding_box()["height"] <= 70
        expect(page.locator(".conversation-list")).to_be_visible()
        check_control_contrast(page)
        question = page.get_by_role("textbox", name="问题", exact=True)
        question.fill("检查按钮悬停，不提交请求")
        send = page.get_by_role("button", name="发送", exact=True)
        send.hover()
        page.wait_for_timeout(200)
        colors = send.evaluate("""node => ({background: getComputedStyle(node).backgroundColor,
            text: getComputedStyle(node).color})""")
        assert color_contrast(colors["background"], colors["text"]) >= 4.5, colors
        confirm = page.get_by_role("button", name="确认建单", exact=True)
        confirm.hover()
        page.wait_for_timeout(200)
        colors = confirm.evaluate("""node => ({background: getComputedStyle(node).backgroundColor,
            text: getComputedStyle(node).color})""")
        assert color_contrast(colors["background"], colors["text"]) >= 4.5, colors
        question.fill("")
        page.locator(".message-list").evaluate("node => node.scrollTop = 0")
        expect(page.locator(".answer-inspector")).to_have_count(0)
        expect(page.get_by_role("button", name="资料", exact=True)).to_have_count(0)
        footer = page.locator(".answer-footer").filter(has=page.locator(".sources")).first
        source = footer.locator(".sources > summary").bounding_box()
        copy = footer.locator(".copy-answer").bounding_box()
        assert abs(source["y"] + source["height"] / 2 - copy["y"] - copy["height"] / 2) < 5
        page.screenshot(path=str(output / "desktop-1672.png"), full_page=True)
        for width in (1440, 1280):
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(150)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "页面水平溢出"
            box = page.locator(".composer").bounding_box()
            assert box and box["y"] + box["height"] <= 900, "输入框被裁切"
            page.screenshot(path=str(output / f"desktop-{width}.png"), full_page=True)
        page.get_by_role("button", name="查看引用1", exact=True).click()
        expect(page.get_by_role("dialog")).to_contain_text("核对设备网络状态")
        page.get_by_role("button", name="关闭弹窗").click()
        denied = True
        page.get_by_role("button", name="查看引用1", exact=True).click()
        expect(page.get_by_role("dialog").get_by_role("alert")).to_contain_text("引用资料已不可访问")
        page.get_by_role("button", name="关闭弹窗").click()
        expect(page.locator(".header-search")).to_have_count(0)
        expect(page.locator(".current-conversation")).to_have_count(0)
        expect(page.locator(".scope-tags")).to_have_count(0)
        expect(page.locator(".conversation-list .scope-bar")).to_be_visible()
        page.get_by_label("用户菜单").click()
        expect(page.locator(".dropdown").get_by_role("button", name="个人信息")).to_have_count(0)
        page.keyboard.press("Escape")
        page.get_by_role("textbox", name="筛选当前对话列表").fill("保修")
        expect(page.locator(".history-item")).to_have_count(1)
        page.goto("http://localhost:5173/support?workspaceId=w1&knowledgeBaseId=kb1&conversationId=missing")
        expect(page.locator(".conversation-heading")).to_contain_text("新对话")
        expect(page).not_to_have_url(re.compile("conversationId=missing"))
        expect(page.locator(".message-error")).to_have_count(0)
        page.goto("http://localhost:5173/support?workspaceId=w1&knowledgeBaseId=kb1&conversationId=unavailable")
        expect(page.locator(".message-error")).to_contain_text("历史消息暂不可用")
        assert "conversationId=unavailable" in page.url
        history_recovered = True
        page.locator(".message-error").get_by_role("button", name="重试", exact=True).click()
        expect(page.locator(".message-error")).to_have_count(0)
        expect(page.locator(".message-bubble").first).to_be_visible()
        page.goto("http://localhost:5173/support?workspaceId=w1&knowledgeBaseId=kb1&conversationId=older")
        expect(page.locator(".message-bubble").first).to_be_visible()
        assert "conversationId=older" in page.url
        sources[0]["title"] = "企业设备网络接入与现场故障排查操作说明" * 6
        page.reload()
        source_group = page.locator(".sources").first
        source_group.locator(":scope > summary").click()
        source_group.locator("details > summary").first.click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        source_box = source_group.bounding_box()
        copy_box = page.locator(".copy-answer").first.bounding_box()
        assert source_box["x"] + source_box["width"] <= copy_box["x"], "长引用与复制重叠"
        page.screenshot(path=str(output / "references-long-desktop.png"), full_page=True)
        print("通过：移除右栏、引用复制同行、失效会话恢复、服务器错误保留重试、旧会话深链接")
        for mode, url in (("agent", "/support"), ("knowledge", "/support/knowledge")):
            page.goto(f"http://localhost:5173{url}?workspaceId=w1&knowledgeBaseId=kb1")
            expect(page.locator(".message-bubble").first).to_be_visible()
            page.get_by_role("button", name="开始另一段对话", exact=True).click()
            expect(page.locator(".empty")).to_be_visible()
            area = page.locator(".message-list").bounding_box()
            heading = page.locator(".empty > p").bounding_box()
            assert abs(area["x"] + area["width"] / 2 - heading["x"] - heading["width"] / 2) < 12
            expect(page.locator(".answer-inspector")).to_have_count(0)
            page.screenshot(path=str(output / f"empty-{mode}.png"), full_page=True)
        validation = page.evaluate("""async () => {
            const { responseError } = await import('/src/utils/requestError.ts');
            return [responseError([{loc:['body','content'],type:'string_too_long',ctx:{max_length:3000}}], '请求失败'),
                    responseError({message:'请求受限'}, '请求失败'), responseError({}, '请求失败')];
        }""")
        assert validation == ["问题内容不能超过 3000 个字符", "请求受限", "请求失败"]
        for width in (1280, 768, 360):
            page.set_viewport_size({"width": width, "height": 900})
            page.locator(".composer textarea").focus()
            expect(page.locator(".composer textarea")).to_be_focused()
            focus = page.locator(".composer").evaluate("""node => {
                const style = getComputedStyle(node);
                const box = node.getBoundingClientRect();
                return {width: parseFloat(style.outlineWidth), style: style.outlineStyle,
                    left: box.left, right: box.right, bottom: box.bottom};
            }""")
            assert focus["width"] >= 2 and focus["style"] == "solid", focus
            assert focus["left"] >= 4 and focus["right"] <= width - 4 and focus["bottom"] <= 896, focus
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "焦点态页面横向溢出"
            page.screenshot(path=str(output / f"focus-{width}.png"), full_page=True)
        assert not errors, errors
        browser.close()
    print("通过：真实 Vue 页面 + 模拟接口；引用、单一审批卡、会话筛选、三种桌面宽度无横向溢出")


if __name__ == "__main__":
    main()
