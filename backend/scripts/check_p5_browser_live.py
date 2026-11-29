"""真实页面验收：使用演示资料与临时会话，会调用已配置的模型。"""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from app.core.config import get_settings
from scripts.manage_p5_demo import BASE, WORKSPACE, api_client


def main():
    output = Path(__file__).resolve().parents[1] / "test-artifacts" / "p5-demo"
    output.mkdir(parents=True, exist_ok=True)
    with api_client() as client, sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        try:
            context = browser.new_context(viewport={"width": 1440, "height": 1000})
            name = get_settings().session_cookie_name
            context.add_cookies([{"name": name, "value": client.cookies.get(name), "url": "http://localhost:5173"}])
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://localhost:5173/w/{WORKSPACE}/knowledge/{BASE}/documents")
            expect(page.get_by_role("button", name="预览", exact=True)).to_have_count(3)
            page.get_by_role("button", name="预览", exact=True).first.click()
            preview = page.get_by_role("dialog")
            expect(preview.get_by_text("索引完成", exact=True)).to_be_visible(timeout=15000)
            expect(preview.locator(".markdown-body")).to_be_visible()
            preview.get_by_role("button", name="关闭弹窗").click()
            print("通过：真实文档列表、正文预览与索引状态", flush=True)

            page.get_by_role("button", name="知识库问答", exact=True).click()
            dialog = page.get_by_role("dialog", name="知识库问答", exact=True)
            question = dialog.get_by_role("textbox", name="问题")
            question.fill("PD-AIR-01 的 E02 是什么意思，应该怎么处理？")
            dialog.get_by_role("button", name="发送", exact=True).click()
            expect(dialog.locator("article")).to_be_visible(timeout=90000)
            # 首段出现时仍在生成，证明页面未等待完整响应才显示。
            expect(dialog.get_by_role("button", name="停止生成")).to_be_visible()
            expect(dialog.get_by_text("回答完成", exact=True)).to_be_visible(timeout=90000)
            expect(dialog.locator("article")).to_contain_text("仓盖")
            dialog.locator("summary").first.click()
            expect(dialog.locator("details[open]")).to_be_visible()
            page.screenshot(path=str(output / "live-answer-desktop.png"))
            print("通过：真实分段显示、完整回答与来源展开", flush=True)

            question.fill("请详细介绍演示资料中的设备维护和售后处理步骤。")
            dialog.get_by_role("button", name="发送", exact=True).click()
            expect(dialog.locator("article")).to_be_visible(timeout=90000)
            dialog.get_by_role("button", name="停止生成").click()
            expect(dialog.get_by_text("已停止，回答未完成", exact=True)).to_be_visible()
            dialog.get_by_role("button", name="关闭弹窗").click()
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("button", name="知识库问答", exact=True).click()
            expect(dialog.get_by_role("textbox", name="问题")).to_have_value("")
            expect(dialog.locator("article")).to_have_count(0)
            page.screenshot(path=str(output / "live-answer-mobile.png"))
            assert not errors, errors
            print("通过：真实生成中停止、重开清空、无页面异常；临时会话随后撤销", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
