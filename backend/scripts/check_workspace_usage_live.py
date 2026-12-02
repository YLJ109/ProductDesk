"""真实用量 HTTP、数据库和页面验收；连接一次性隔离服务。"""

from datetime import datetime, timedelta
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:18091"


def main():
    """不拦截 API，数据库数据来自临时服务夹具，非供应商模型。"""
    output = Path("test-artifacts/workspace-usage")
    output.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            owner = browser.new_context(viewport={"width": 1440, "height": 900})
            page = owner.new_page()
            page.goto(BASE + "/__test/session/user")
            scope = owner.request.get(BASE + "/__test/usage-scope").json()
            wid, other_wid = scope["workspace_id"], scope["other_workspace_id"]
            endpoint = BASE + f"/api/v1/workspaces/{wid}/usage"
            response = owner.request.get(endpoint)
            assert response.status == 200, response.text()
            data = response.json()
            groups = {row["model"]: row for row in data["groups"]}
            assert set(groups) == {"known-model", "unknown-model"}, data
            known = groups["known-model"]
            assert known["calls"] == 2 and known["known_usage_calls"] == 1
            assert known["reported_total_tokens"] == 6 and known["failed_calls"] == 1
            assert known["total_duration_ms"] == 30
            assert groups["unknown-model"]["reported_total_tokens"] is None
            assert response.headers["cache-control"] == "no-store"
            assert "PRIVATE_BODY" not in response.text()
            assert owner.request.get(BASE + f"/api/v1/workspaces/{other_wid}/usage").status == 404
            end = datetime.fromisoformat(scope["usage_time"])
            boundary = owner.request.get(
                endpoint, params={"start_at": (end - timedelta(days=1)).isoformat(), "end_at": end.isoformat()}
            )
            assert boundary.status == 200 and boundary.json()["groups"] == []
            assert (
                owner.request.get(
                    endpoint, params={"start_at": "2026-01-01T00:00:00Z", "end_at": "2026-03-01T00:00:00Z"}
                ).status
                == 400
            )
            assert owner.request.get(endpoint, params={"start_at": "2026-01-01T00:00:00"}).status == 422
            for role, expected in (("member", 403), ("admin", 404)):
                context = browser.new_context()
                test_page = context.new_page()
                test_page.goto(BASE + "/__test/session/" + role)
                assert context.request.get(endpoint).status == expected
                test_page.goto(BASE + f"/w/{wid}/usage")
                expect(test_page.get_by_role("alert")).to_be_visible()
                expect(test_page.locator("table")).to_have_count(0)
                context.close()
            page.goto(BASE + f"/w/{wid}/usage")
            expect(page.get_by_text("known-model", exact=True)).to_be_visible()
            expect(page.get_by_role("link", name="成员与邀请", exact=True)).to_have_count(0)
            expect(page.get_by_text("按调用保存时间统计", exact=True)).to_have_count(0)
            expect(page.locator(".usage-page .explanation")).to_have_count(0)
            assert page.locator(".usage-page > p.muted").count() == 0

            expect(page.get_by_text("未知", exact=True)).to_be_visible()
            expect(page.get_by_text("1 / 2 次", exact=True)).to_be_visible()
            for width in (1440, 390):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                if width == 1440:
                    space_box = page.get_by_label("工作空间").bounding_box()
                    period_box = page.get_by_label("统计范围").bounding_box()
                    assert space_box and period_box and abs(space_box["y"] - period_box["y"]) < 2
                    assert period_box["width"] <= 200
                page.screenshot(path=str(output / f"usage-{width}.png"))
            page.get_by_label("统计范围").click()
            page.get_by_role("option", name="最近 30 天").click()
            expect(page.get_by_text("known-model", exact=True)).to_be_visible()
            assert owner.request.post(BASE + "/__test/revoke-usage").status == 200
            assert owner.request.get(endpoint).status == 404
            page.get_by_role("button", name="刷新", exact=True).click()
            expect(page.get_by_role("alert")).to_be_visible()
            expect(page.locator("table")).to_have_count(0)
            browser.close()
        print("PASS: 真实汇总、未知覆盖、空间隔离、成员/平台权限、撤权、时间窗口及桌面/手机页面")
    finally:
        with httpx.Client(trust_env=False) as client:
            client.post(BASE + "/__test/finish")


if __name__ == "__main__":
    main()
