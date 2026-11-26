"""浏览器请求转发到真实 FastAPI/数据库/Redis；SMTP 替换，数据库保存点回滚。

需要前端开发服务，以及 uv run --with playwright --with httpx。
答案仅在测试进程读取 Redis 后用于定位鼠标，不暴露给浏览器或应用接口。
此测试覆盖交互与真实业务集成，不模拟生产网络或证明真人识别强度。
"""

import argparse
import json
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import mailer, security
from app.database import engine, get_db
from app.main import app
from app.models.user import User
from app.redis_client import redis_client
from app.repositories import auth as repository


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:5174")
    parser.add_argument("--browser-executable")
    parser.add_argument("--screenshots")
    args = parser.parse_args()
    marker = uuid4().hex
    email = f"browser-{marker}@example.com"
    password, new_password = "Browser-check-2026!", "New-browser-2026!"
    keys = {
        repository.password_failures_key(email),
        repository.cooldown_key(email),
        repository.human_rate_key("email", email),
    }
    for purpose in ("login", "reset_password"):
        keys.update((repository.challenge_key(email, purpose=purpose), repository.attempts_key(email, purpose=purpose)))
    previous = app.dependency_overrides.copy()
    stats = {"password_requests": 0, "verify_requests": 0, "target": 0}
    checked = 0
    settings = get_settings()

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection, ExitStack() as stack:
            outer = connection.begin()

            def isolated_db():
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    yield session

            app.dependency_overrides[get_db] = isolated_db
            try:
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    with session.begin():
                        session.add(User(email=email, password_hash=security.hash_password(password)))
                client = stack.enter_context(TestClient(app))
                smtp = stack.enter_context(patch.object(mailer.smtplib, "SMTP_SSL"))
                smtp.return_value.__enter__.return_value.send_message.return_value = {}
                stack.enter_context(patch.object(security, "generate_code", return_value="222222"))
                playwright = stack.enter_context(sync_playwright())
                launch_options = {"headless": True}
                if args.browser_executable:
                    launch_options["executable_path"] = args.browser_executable
                browser = playwright.chromium.launch(**launch_options)
                stack.callback(browser.close)
                context = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True)
                page = context.new_page()
                page_errors = []
                page.on("pageerror", lambda error: page_errors.append(str(error)))

                def bridge(route):
                    path = route.request.url.split("/api/v1", 1)[1]
                    headers = {
                        key: value
                        for key, value in route.request.headers.items()
                        if key not in ("host", "content-length", "cookie", "accept-encoding")
                    }
                    # 对应已配置的开发来源；应用逻辑仍执行真实 Origin 和 CSRF 校验。
                    headers["origin"] = settings.trusted_origins[0]
                    response = client.request(
                        route.request.method, "/api/v1" + path, content=route.request.post_data, headers=headers
                    )
                    for cookie_name, key_function in (
                        ("productdesk_prelogin", repository.prelogin_key),
                        ("productdesk_session", repository.session_key),
                    ):
                        value = response.cookies.get(cookie_name)
                        if value:
                            keys.add(key_function(value))
                    if path == "/auth/login/password":
                        stats["password_requests"] += 1
                    if path == "/auth/human/verify":
                        stats["verify_requests"] += 1
                    if path == "/auth/human/challenge" and response.status_code == 200:
                        prelogin = client.cookies["productdesk_prelogin"]
                        binding = repository.human_binding(email, prelogin)
                        keys.update(
                            (repository.human_challenge_key(binding), repository.human_rate_key("browser", prelogin))
                        )
                        stats["target"] = json.loads(redis_client.get(repository.human_challenge_key(binding)))[
                            "target"
                        ]
                    if path == "/auth/human/verify" and response.status_code == 200:
                        keys.add(repository.human_ticket_key(response.json()["verification_token"]))
                    forwarded = {
                        key: value
                        for key, value in response.headers.items()
                        if key not in ("content-length", "content-encoding", "transfer-encoding")
                    }
                    route.fulfill(status=response.status_code, headers=forwarded, body=response.content)

                page.route("**/api/v1/**", bridge)

                def capture(name):
                    if args.screenshots:
                        directory = Path(args.screenshots)
                        directory.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(directory / name), full_page=True)

                def drag(target: float, touch=False):
                    expect(page.locator(".slider-thumb")).to_be_enabled()
                    box = page.locator(".slider-thumb").bounding_box()
                    travel = page.locator(".slider-track").evaluate(
                        "element => element.clientWidth - element.querySelector('button').offsetWidth - 8"
                    )
                    distance = target / (320 - 52) * travel
                    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                    cdp = context.new_cdp_session(page) if touch else None
                    if touch:
                        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
                    else:
                        page.mouse.move(x, y)
                        page.mouse.down()
                    for step in range(1, 13):
                        next_x = x + distance * step / 12
                        if touch:
                            cdp.send(
                                "Input.dispatchTouchEvent",
                                {"type": "touchMove", "touchPoints": [{"x": next_x, "y": y}]},
                            )
                        else:
                            page.mouse.move(next_x, y)
                        page.wait_for_timeout(25)
                    if touch:
                        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
                        cdp.detach()
                    else:
                        page.mouse.up()

                page.goto(args.base_url + "/login?mode=password")
                expect(page).to_have_title("登录 · 产品工作台")
                check(page.locator(".field-help, .eyebrow, .login-description").count() == 0, "登录页不显示常驻说明")
                expect(page.locator(".brand-logo")).to_be_visible()
                check(
                    page.locator(".brand-logo").evaluate("image => image.complete && image.naturalWidth > 0"),
                    "AI Logo 加载成功",
                )
                page.locator("#login-email").fill(email)
                page.locator("#login-password").fill("12345678")
                page.locator(".login-submit").click()
                expect(page.locator(".request-error")).to_contain_text("英文字母")
                check(stats["password_requests"] == 0, "密码格式错误只显示错误，不提交登录")
                capture("login-compact.png")
                for _ in range(3):
                    page.locator("#login-password").fill("Wrong-password-2026!")
                    page.locator(".login-submit").click()
                    expect(page.locator("#login-password")).to_have_value("")
                expect(page.locator("dialog[open]")).to_be_visible()
                expect(page.locator(".puzzle-background")).to_be_visible()
                expect(page.locator(".slider-thumb")).to_be_enabled()
                check(stats["password_requests"] == 3, "真实第三次密码失败打开拼图")
                capture("slider-mobile.png")
                drag(20)
                expect(page.locator(".verification-error")).to_contain_text("未对齐")
                check(page.locator("dialog[open]").count() == 1, "错误位置不会关闭弹窗或假装通过")
                drag(stats["target"])
                expect(page.locator("dialog")).to_have_count(0)
                expect(page.locator(".request-success")).to_contain_text("验证通过")
                page.locator("#login-password").fill(password)
                page.locator(".login-submit").click()
                expect(page).to_have_url(args.base_url + "/products")
                check(client.get("/api/v1/auth/me").status_code == 200, "鼠标拼图通过后真实密码登录成功")
                page.get_by_role("button", name="退出登录", exact=True).click()
                expect(page).to_have_url(args.base_url + "/login")

                # 再次触发服务端限制，以真实触摸事件验证手机拖动。
                for _ in range(3):
                    repository.record_password_failure(redis_client, email, ttl_seconds=60)
                page.locator(".login-modes button").nth(1).click()
                page.locator("#login-email").fill(email)
                page.locator("#login-password").fill(password)
                page.locator(".login-submit").click()
                expect(page.locator(".slider-thumb")).to_be_enabled()
                drag(stats["target"], touch=True)
                expect(page.locator("dialog")).to_have_count(0)
                page.locator("#login-password").fill(password)
                page.locator(".login-submit").click()
                expect(page).to_have_url(args.base_url + "/products")
                check(stats["verify_requests"] == 3, "手机触摸拼图与后端验证成功")
                page.get_by_role("button", name="退出登录", exact=True).click()
                expect(page).to_have_url(args.base_url + "/login")

                page.locator(".login-modes button").nth(1).click()
                page.locator(".forgot-link").click()
                expect(page).to_have_title("重置密码 · 产品工作台")
                check(page.locator(".field-help, .description, .eyebrow").count() == 0, "重置页无常驻说明")
                page.locator("#reset-email").fill(email)
                page.locator(".code-row button").click()
                expect(page.locator(".notice.success")).to_be_visible()
                expect(page.locator(".code-row button")).to_be_disabled()
                page.locator("#reset-code").fill("222222")
                page.locator("#reset-password").fill(new_password)
                page.locator("#reset-confirm-password").fill("Different-2026!")
                page.locator(".primary-button").click()
                expect(page.locator(".notice.error")).to_contain_text("不一致")
                capture("reset-compact.png")
                page.locator("#reset-confirm-password").fill(new_password)
                page.locator(".primary-button").click()
                expect(page).to_have_url(args.base_url + "/login?mode=password&passwordReset=success")
                expect(page.locator("#login-password")).to_be_visible()
                page.locator("#login-email").fill(email)
                page.locator("#login-password").fill(new_password)
                page.locator(".login-submit").click()
                expect(page).to_have_url(args.base_url + "/products")
                check(
                    smtp.return_value.__enter__.return_value.send_message.call_count == 1,
                    "重置真实业务闭环成功，邮件仅经过模拟 SMTP",
                )
                check(not page_errors, "浏览器无未处理 JavaScript 异常")
                check(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "手机尺寸无横向溢出")
            finally:
                outer.rollback()
        with Session(engine) as session:
            check(
                session.scalar(select(func.count()).select_from(User).where(User.email == email)) == 0, "测试账号已回滚"
            )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        try:
            redis_client.delete(*keys)
        finally:
            engine.dispose()
    print(f"浏览器与真实认证业务集成通过：{checked} 项；未发送真实邮件。")


if __name__ == "__main__":
    main()
