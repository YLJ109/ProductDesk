"""真实浏览器/HTTP/数据库/加密/模型工厂切换验收，模型端点为离线夹具。"""

from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:18091"


def write_body(data, version=None):
    """从公开配置构造写入，不传只读密钥标志。"""
    fields = ("base_url", "model", "timeout_seconds", "max_tokens", "stream_usage")
    return {
        "expected_version": data["version"] if version is None else version,
        "active_provider": data["active_provider"],
        "cloud": {key: data["cloud"][key] for key in fields},
        "local": {key: data["local"][key] for key in fields},
        "reason": "并发验收",
    }


def main():
    """业务 API 不拦截，测试模型仅接收固定短提示。"""
    output = Path("test-artifacts/model-configuration")
    output.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            context = browser.new_context(viewport={"width": 1440, "height": 1000})
            page = context.new_page()
            page.goto(BASE + "/__test/session/admin")
            page.get_by_role("link", name="模型配置", exact=True).click()
            expect(page.get_by_label("云端 API接口地址")).to_be_visible()
            assert page.locator(".model-settings h1, .model-settings > header").count() == 0
            assert page.locator("main.content").evaluate("el => getComputedStyle(el).paddingLeft") == "24px"
            assert context.request.get(BASE + "/api/v1/client-config").json() == {"chat_input_max_chars": 2000}
            endpoint = "http://127.0.0.1:8000/__model/v1"
            page.get_by_label("云端 API接口地址").fill(endpoint)
            page.get_by_label("云端 API模型名称").fill("cloud-test")
            page.get_by_label("云端 APIAPI 密钥").fill("browser-secret")
            page.get_by_label("本地 Ollama接口地址").fill(endpoint)
            page.get_by_label("本地 Ollama模型名称").fill("local-test")
            page.get_by_label("使用云端 API", exact=True).check()
            page.get_by_label("变更原因").fill("切换云端验收")
            with page.expect_response(
                lambda response: response.request.method == "PUT" and response.url.endswith("/platform/model-config")
            ) as saved:
                page.get_by_role("button", name="保存并应用").click()
            assert saved.value.status == 200
            expect(page.get_by_label("变更原因")).to_have_value("")
            expect(page.get_by_label("云端 APIAPI 密钥")).to_have_value("")
            data = context.request.get(BASE + "/api/v1/platform/model-config").json()
            assert data["version"] == 1 and data["cloud"]["has_api_key"]
            assert "browser-secret" not in str(data)
            runtime = context.request.get(BASE + "/__test/runtime-model").json()
            assert runtime["model"] == "cloud-test" and "cloud-test" in runtime["answer"]
            page.get_by_label("使用本地 Ollama", exact=True).check()
            page.get_by_label("变更原因").fill("切换本地验收")
            with page.expect_response(
                lambda response: response.request.method == "PUT" and response.url.endswith("/platform/model-config")
            ) as saved:
                page.get_by_role("button", name="保存并应用").click()
            assert saved.value.status == 200
            expect(page.get_by_label("变更原因")).to_have_value("")
            runtime = context.request.get(BASE + "/__test/runtime-model").json()
            assert runtime["provider"] == "ollama" and runtime["model"] == "local-test"
            cloud = page.locator(".connection-card").filter(has=page.get_by_label("使用云端 API", exact=True))
            cloud.get_by_role("button", name="测试连接").click()
            expect(page.get_by_text("连接成功，模型可响应", exact=False)).to_be_visible()
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 1000})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=str(output / f"models-{width}.png"))
            csrf = context.request.get(BASE + "/api/v1/auth/csrf").json()["csrf_token"]
            headers = {"X-CSRF-Token": csrf}
            data = context.request.get(BASE + "/api/v1/platform/model-config").json()
            concurrent = context.request.put(
                BASE + "/api/v1/platform/model-config", data=write_body(data), headers=headers
            )
            assert concurrent.status == 200
            page.get_by_label("变更原因").fill("旧版本提交验收")
            page.get_by_role("button", name="保存并应用").click()
            expect(page.get_by_role("button", name="刷新配置", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="保存并应用")).to_be_disabled()
            page.get_by_role("button", name="刷新配置", exact=True).click()
            expect(page.get_by_label("变更原因")).to_have_value("")
            data = context.request.get(BASE + "/api/v1/platform/model-config").json()
            bad = write_body(data)
            bad["local"]["base_url"] = "http://169.254.169.254/v1"
            assert context.request.put(BASE + "/api/v1/platform/model-config", data=bad, headers=headers).status == 422
            ordinary = browser.new_context()
            other = ordinary.new_page()
            other.goto(BASE + "/__test/session/user")
            other.goto(BASE + "/platform/models")
            expect(other.get_by_role("alert")).to_be_visible()
            expect(other.locator("form")).to_have_count(0)
            user_csrf = ordinary.request.get(BASE + "/api/v1/auth/csrf").json()["csrf_token"]
            assert (
                ordinary.request.put(
                    BASE + "/api/v1/platform/model-config", data=write_body(data), headers={"X-CSRF-Token": user_csrf}
                ).status
                == 403
            )
            browser.close()
        print("PASS: 真实网页云端/本地保存切换、加密不回显、真实工厂访问离线端点、连接测试、并发冲突、权限与桌面/手机")
    finally:
        with httpx.Client(trust_env=False) as client:
            client.post(BASE + "/__test/finish")


if __name__ == "__main__":
    main()
