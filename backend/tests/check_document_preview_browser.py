"""预览界面检查：模拟 API，不连接业务数据库或调用 MinerU。"""

import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def main() -> None:
    timestamp = "2026-11-29T00:00:00Z"
    document = {"id": "doc", "filename": "产品安装与维护手册.pdf", "size_bytes": 1024, "created_at": timestamp}
    state = {"ready": True, "status": "succeeded", "retries": 0, "role": "owner", "lookups": 0}
    delayed_previews = []  # 保留一次旧请求，模拟切换版本后才返回的网络响应
    state.update(hold_preview=False, version_text=False, long_text=False, index_status="succeeded", index_retries=0)

    def respond(route):
        path = route.request.url.split("/api/v1")[-1].split("?")[0]
        status = 200
        if path == "/auth/me":
            body = {"id": "user", "email": "demo@example.com"}
        elif path.endswith("/members"):
            body = [{"user_id": "user", "role": state["role"]}]
        elif path == "/auth/csrf":
            body = {"csrf_token": "a" * 43}
        elif path.endswith("/index") or path.endswith("/retry-index"):
            if path.endswith("/retry-index"):
                assert route.request.headers.get("x-csrf-token") == "a" * 43
                state["index_retries"] += 1
                state["index_status"] = "queued"
            body = {"id": "index-job", "status": state["index_status"], "attempt": 1, "progress": 0}
        elif "/jobs/by-version/" in path or path.endswith("/retry"):
            if "/jobs/by-version/" in path:
                state["lookups"] += 1  # 统计状态请求，验证弹窗关闭后不再轮询
            if path.endswith("/retry"):
                assert route.request.headers.get("x-csrf-token") == "a" * 43
                state["retries"] += 1
                state["status"] = "queued"
            body = {
                "id": "job",
                "document_version_id": path.rsplit("/", 1)[-1] if "/by-version/" in path else "v1",
                "status": state["status"],
                "attempt": 2,
                "progress": 0,
                "error_code": "parse_timeout" if state["status"] == "failed" else None,
            }
        elif path.endswith("/knowledge-bases"):
            body = [{"id": "kb", "name": "产品知识库"}]
        elif path.endswith("/documents"):
            body = {"items": [document], "total": 1, "page": 1, "page_size": 10}
        elif path.endswith("/versions"):
            body = [
                {
                    "id": version,
                    "document_id": "doc",
                    "status": "parsing",
                    "created_at": timestamp,
                    "updated_at": timestamp,
                }
                for version in ("v1", "v0")
            ]
        elif path.endswith("/preview"):
            if state["hold_preview"]:
                state["hold_preview"] = False
                delayed_previews.append(route)
                return
            if state["ready"]:
                text = "# 安装说明\n\n第一步：连接设备。\n\n| 项目 | 内容 |\n| --- | --- |\n| 电源 | 220V |\n\n<script>window.previewInjected=true</script>\n\n![外部图片](https://example.com/private.png)\n"
                if state["version_text"] and "/v0/" in path:
                    text = "# 旧版本正文\n\n只属于旧版本的内容。"
                if state["long_text"]:
                    text = "# 长文第一页\n\n" + ("长正文 😀\n\n" * 6000) + "末尾标记"
                body = {
                    "document_id": "doc",
                    "version_id": path.split("/versions/")[-1].split("/")[0],
                    "filename": document["filename"],
                    "content": {"parser_version": "test-v1", "blocks": [{"text": text, "page_number": None}]},
                }
            else:
                status, body = 409, {"detail": "当前版本尚无可预览的解析结果"}
        else:
            status, body = 404, {"detail": "未模拟的接口"}
        route.fulfill(status=status, content_type="application/json", body=json.dumps(body))

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 950})
            page.route("**/api/v1/**", respond)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto("http://localhost:5173/w/space/knowledge/kb/documents")
            page.get_by_role("button", name="预览", exact=True).click()
            dialog = page.get_by_role("dialog", name=document["filename"])
            expect(dialog.get_by_role("heading", name="安装说明")).to_be_visible()
            expect(dialog.get_by_text("解析完成", exact=True)).to_be_visible()
            expect(dialog.locator("table")).to_be_visible()
            expect(dialog.get_by_text("索引完成", exact=True)).to_be_visible()
            state["index_status"] = "failed"
            dialog.get_by_role("button", name="刷新索引状态").click()
            expect(dialog.get_by_role("button", name="重新索引", exact=True)).to_be_visible()
            expect(dialog.get_by_role("heading", name="安装说明")).to_be_visible()
            dialog.get_by_role("button", name="重新索引", exact=True).click()
            expect(dialog.get_by_text("索引排队中", exact=True)).to_be_visible()
            assert state["index_retries"] == 1
            state["index_status"] = "succeeded"
            expect(dialog.get_by_text("索引完成", exact=True)).to_be_visible(timeout=8000)
            dialog.get_by_role("combobox", name="预览版本").click()
            page.get_by_role("option").last.click()
            expect(dialog.get_by_role("heading", name="安装说明")).to_be_visible()
            assert dialog.locator("img").count() == 0
            assert page.evaluate("window.previewInjected") is None
            state.update(hold_preview=True, version_text=True)
            dialog.get_by_role("button", name="刷新预览").click()
            page.wait_for_function(
                "document.querySelector('[aria-label=\"文档预览正文\"]')?.getAttribute('aria-busy') === 'true'"
            )
            # 等待目标预览请求被拦截，而非用固定延时猜测网络到达时间。
            for _ in range(100):
                if delayed_previews:
                    break
                page.wait_for_timeout(50)
            assert delayed_previews, "未捕获待返回的旧预览请求"
            dialog.get_by_role("combobox", name="预览版本").click()
            page.get_by_role("option").last.click()
            expect(dialog.get_by_role("heading", name="旧版本正文")).to_be_visible()
            stale_body = {
                "document_id": "doc",
                "version_id": "v1",
                "filename": document["filename"],
                "content": {"parser_version": "test-v1", "blocks": [{"text": "# 过期正文"}]},
            }
            with page.expect_response(lambda response: "/versions/v1/preview" in response.url):
                delayed_previews.pop().fulfill(content_type="application/json", body=json.dumps(stale_body))
            page.wait_for_timeout(150)  # 等待浏览器完成响应处理及 Vue 更新
            expect(dialog.get_by_role("heading", name="旧版本正文")).to_be_visible()
            expect(dialog.get_by_role("heading", name="过期正文")).to_have_count(0)
            state["version_text"] = False
            dialog.get_by_role("button", name="刷新预览").click()
            expect(dialog.get_by_role("heading", name="安装说明")).to_be_visible()
            output = Path("test-artifacts/document-preview-desktop.png")
            output.parent.mkdir(exist_ok=True)
            page.screenshot(path=str(output))
            state["long_text"] = True
            dialog.get_by_role("button", name="刷新预览").click()
            expect(dialog.get_by_role("heading", name="长文第一页")).to_be_visible()
            expect(dialog.get_by_role("navigation", name="正文分段预览")).to_be_visible()
            assert len(dialog.locator(".markdown-body").inner_text()) < 17000
            expect(dialog.locator(".markdown-body")).not_to_contain_text("末尾标记")
            while dialog.get_by_role("button", name="下一段", exact=True).is_enabled():
                dialog.get_by_role("button", name="下一段", exact=True).click()
            expect(dialog.locator(".markdown-body")).to_contain_text("末尾标记")
            state["long_text"] = False
            state["ready"] = False
            dialog.get_by_role("button", name="刷新预览").click()
            expect(dialog.get_by_role("alert")).to_contain_text("尚无可预览")
            expect(dialog.get_by_role("heading", name="安装说明")).to_have_count(0)
            state["ready"] = True
            dialog.get_by_role("button", name="重试", exact=True).click()
            expect(dialog.get_by_role("heading", name="安装说明")).to_be_visible()
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path="test-artifacts/document-preview-mobile.png")
            assert dialog.bounding_box()["width"] <= 390
            state["status"] = "failed"
            dialog.get_by_role("button", name="刷新预览").click()
            expect(dialog.get_by_role("button", name="重新解析", exact=True)).to_be_visible()
            dialog.get_by_role("button", name="重新解析", exact=True).click()
            expect(dialog.get_by_text("排队中", exact=True)).to_be_visible()
            assert state["retries"] == 1
            state["status"] = "succeeded"
            expect(dialog.get_by_role("heading", name="安装说明")).to_be_visible(timeout=8000)
            dialog.get_by_role("button", name="关闭弹窗").click()
            expect(dialog).to_have_count(0)
            state["status"] = "queued"
            page.get_by_role("button", name="预览", exact=True).click()
            expect(dialog.get_by_text("排队中", exact=True)).to_be_visible()
            dialog.get_by_role("button", name="关闭弹窗").click()
            expect(dialog).to_have_count(0)
            lookups_after_close = state["lookups"]
            page.wait_for_timeout(3500)  # 超过一次轮询间隔，不能出现新的状态请求
            assert state["lookups"] == lookups_after_close, "关闭预览后仍在请求任务状态"
            state["role"] = "member"
            state["status"] = "failed"
            page.reload()
            page.get_by_role("button", name="预览", exact=True).click()
            dialog = page.get_by_role("dialog", name=document["filename"])
            expect(dialog.get_by_text("解析失败", exact=True)).to_be_visible()
            expect(dialog.get_by_role("button", name="重新解析", exact=True)).to_have_count(0)
            state["status"] = "succeeded"
            state["index_status"] = "failed"
            dialog.get_by_role("button", name="刷新预览").click()
            expect(dialog.get_by_text("索引失败", exact=True)).to_be_visible()
            expect(dialog.get_by_role("button", name="重新索引", exact=True)).to_have_count(0)
            assert not errors, errors
            print(
                "预览浏览器检查通过：正文/表格、HTML禁用、版本切换隔离迟到响应、错误重试、自动更新、窄屏、关闭停止轮询、成员权限"
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()
