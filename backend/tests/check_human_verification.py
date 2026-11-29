"""滑块真实接口及 Redis 原子性验证。测试内读取答案用于构造请求，公开接口不返回答案。"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from secrets import token_urlsafe
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils.security import hash_password
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.main import app
from app.modules.auth.exceptions import HumanChallengeInvalidError
from app.modules.auth.models.user import User
from app.modules.auth.repositories import challenges as challenges_repository
from app.modules.auth.repositories import passwords as passwords_repository
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.auth.schemas.auth import HumanVerifyRequest
from app.modules.auth.services import challenge as challenge_service


def main() -> None:
    marker = uuid4().hex
    email = f"human-{marker}@example.com"
    password = "Human-check-2026!"
    user_id = uuid4()
    settings = get_settings()
    keys = set()
    checked = 0
    previous = app.dependency_overrides.copy()
    base = "/api/v1/auth"

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def track_response(response):
        if response.status_code == 200:
            data = response.json()
            if "verification_token" in data:
                keys.add(challenges_repository.human_ticket_key(data["verification_token"]))
        for cookie_name, key_function in (
            (get_settings().session_cookie_name, sessions_repository.session_key),
            (get_settings().prelogin_cookie_name, sessions_repository.prelogin_key),
        ):
            token = response.cookies.get(cookie_name)
            if token:
                keys.add(key_function(token))
        return response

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
                        session.add(User(id=user_id, email=email, password_hash=hash_password(password)))

                def browser():
                    client = stack.enter_context(TestClient(app))
                    client.headers["Origin"] = settings.trusted_origins[0]
                    prelogin = track_response(client.get(base + "/prelogin/csrf"))
                    assert prelogin.status_code == 200
                    client.headers["X-CSRF-Token"] = prelogin.json()["csrf_token"]
                    return client

                def issue(client, target_email=email):
                    prelogin = client.cookies[get_settings().prelogin_cookie_name]
                    binding = challenges_repository.human_binding(target_email, prelogin)
                    keys.update(
                        (
                            challenges_repository.human_challenge_key(binding),
                            challenges_repository.human_rate_key("email", target_email),
                            challenges_repository.human_rate_key("browser", prelogin),
                            passwords_repository.password_failures_key(target_email),
                        )
                    )
                    return track_response(client.post(base + "/human/challenge", json={"email": target_email}))

                def answer(client, issued, target_email=email):
                    binding = challenges_repository.human_binding(
                        target_email, client.cookies[get_settings().prelogin_cookie_name]
                    )
                    stored = json.loads(redis_client.get(challenges_repository.human_challenge_key(binding)))
                    return {
                        "email": target_email,
                        "challenge_id": issued.json()["challenge_id"],
                        "distance": stored["target"],
                        "duration_ms": settings.human_min_duration_ms + 5,
                    }

                def verify(client, payload):
                    return track_response(client.post(base + "/human/verify", json=payload))

                def login(client, supplied=password, ticket=None, target_email=email):
                    payload = {"email": target_email, "password": supplied}
                    if ticket is not None:
                        payload["verification_token"] = ticket
                    return track_response(client.post(base + "/login/password", json=payload))

                anonymous = stack.enter_context(TestClient(app))
                check(
                    anonymous.post(base + "/human/challenge", json={"email": email}).status_code == 403,
                    "获取挑战要求预登录 CSRF",
                )
                first = browser()
                for number in (1, 2, 3):
                    result = login(first, supplied="Wrong-password-2026!")
                    check(result.status_code == (403 if number == 3 else 401), f"第 {number} 次密码失败")
                check(login(first).status_code == 403, "第三次失败后正确密码也不能直接登录")
                issued = issue(first)
                check(
                    issued.status_code == 200 and issued.headers.get("cache-control") == "no-store",
                    "挑战签发且禁止缓存",
                )
                check(
                    set(issued.json())
                    == {
                        "challenge_id",
                        "background_image",
                        "piece_image",
                        "image_width",
                        "image_height",
                        "piece_width",
                        "piece_top",
                        "expires_in",
                    },
                    "公开响应不含目标位置或通过票据",
                )
                check(
                    issued.json()["background_image"].startswith("data:image/png;base64,")
                    and issued.json()["piece_image"].startswith("data:image/png;base64,"),
                    "背景与拼图均为真实 PNG",
                )
                payload = answer(first, issued)
                check(
                    anonymous.post(base + "/human/verify", json=payload).status_code == 403,
                    "验证提交同样要求预登录 CSRF",
                )
                time.sleep((settings.human_min_duration_ms + 25) / 1000)
                check(verify(first, {**payload, "distance": 0}).status_code == 400, "错误位置被服务端拒绝")
                check(verify(first, {**payload, "passed": True}).status_code == 422, "前端通过布尔值不能替代验证")
                check(verify(first, {**payload, "duration_ms": 0}).status_code == 400, "零耗时交互被拒绝")
                check(
                    verify(first, {**payload, "email": f"other-{marker}@example.com"}).status_code == 400,
                    "挑战不能跨邮箱使用",
                )
                result = verify(first, payload)
                check(result.status_code == 200, "正确位置与耗时签发票据")
                ticket = result.json()["verification_token"]
                check(redis_client.ttl(challenges_repository.human_ticket_key(ticket)) > 0, "票据具有服务端有效期")
                check(verify(first, payload).status_code == 400, "同一挑战不能重复签发票据")
                second = browser()
                check(login(second, ticket=ticket).status_code == 403, "票据不能跨预登录浏览器使用")
                check(
                    login(first, ticket=ticket, target_email=f"other-{marker}@example.com").status_code == 403,
                    "票据不能跨邮箱使用",
                )
                check(login(first, ticket=token_urlsafe(32)).status_code == 403, "伪造票据不能放行")
                result = login(first, ticket=ticket)
                check(
                    result.status_code == 200 and first.get(base + "/me").json()["id"] == str(user_id),
                    "有效票据加正确密码成功登录",
                )
                check(not redis_client.exists(challenges_repository.human_ticket_key(ticket)), "登录原子消费票据")
                check(login(first, ticket=ticket).status_code == 403, "票据重放被拒绝")

                issued = issue(first)
                payload = answer(first, issued)
                time.sleep((settings.human_min_duration_ms + 25) / 1000)
                ticket = verify(first, payload).json()["verification_token"]
                check(
                    login(first, supplied="Wrong-password-2026!", ticket=ticket).status_code == 401,
                    "人机通过也不能代替正确密码",
                )
                check(
                    not redis_client.exists(challenges_repository.human_ticket_key(ticket)), "错误密码同样消耗本次票据"
                )

                issued = issue(first)
                payload = answer(first, issued)
                time.sleep((settings.human_min_duration_ms + 25) / 1000)
                expired_ticket = verify(first, payload).json()["verification_token"]
                redis_client.pexpire(challenges_repository.human_ticket_key(expired_ticket), 1)
                time.sleep(0.01)
                check(login(first, ticket=expired_ticket).status_code == 403, "过期票据不能登录")

                # 刷新、过期和次数上限使用独立邮箱，不干扰真实账号限流。
                limit_client = browser()
                special_email = f"limits-{marker}@example.com"
                old = issue(limit_client, special_email)
                fresh = issue(limit_client, special_email)
                fresh_answer = answer(limit_client, fresh, special_email)
                check(
                    verify(limit_client, {**fresh_answer, "challenge_id": old.json()["challenge_id"]}).status_code
                    == 400,
                    "刷新拼图使旧挑战失效",
                )
                for _ in range(settings.human_max_attempts):
                    result = verify(limit_client, {**fresh_answer, "distance": 0})
                check(
                    result.status_code == 400 and "次数" in result.json()["detail"]["message"],
                    "错误次数达到上限销毁挑战",
                )
                binding = challenges_repository.human_binding(
                    special_email, limit_client.cookies[get_settings().prelogin_cookie_name]
                )
                check(not redis_client.exists(challenges_repository.human_challenge_key(binding)), "耗尽挑战已删除")
                expiring = issue(limit_client, special_email)
                expiring_answer = answer(limit_client, expiring, special_email)
                redis_client.pexpire(challenges_repository.human_challenge_key(binding), 1)
                time.sleep(0.01)
                check(verify(limit_client, expiring_answer).status_code == 400, "过期挑战不能验证")

                # 并发仅测试 Redis/验证码业务，不跨线程共享 SQLAlchemy Session。
                concurrent_client = browser()
                concurrent_email = f"concurrent-{marker}@example.com"
                issued = issue(concurrent_client, concurrent_email)
                payload = answer(concurrent_client, issued, concurrent_email)
                prelogin = concurrent_client.cookies[get_settings().prelogin_cookie_name]
                binding = challenges_repository.human_binding(concurrent_email, prelogin)
                time.sleep((settings.human_min_duration_ms + 25) / 1000)

                def concurrent_verify(_):
                    try:
                        result = challenge_service.verify_human_challenge(
                            redis_client, HumanVerifyRequest(**payload), prelogin
                        )
                        return result.verification_token
                    except HumanChallengeInvalidError:
                        return None

                with ThreadPoolExecutor(max_workers=8) as pool:
                    tickets = [value for value in pool.map(concurrent_verify, range(8)) if value]
                keys.update(challenges_repository.human_ticket_key(value) for value in tickets)
                check(len(tickets) == 1, "八路并发验证只签发一张票据")
                with ThreadPoolExecutor(max_workers=8) as pool:
                    consumed = list(
                        pool.map(
                            lambda _: challenges_repository.consume_human_ticket(redis_client, tickets[0], binding),
                            range(8),
                        )
                    )
                check(sum(consumed) == 1, "八路并发消费票据只有一次成功")

                rate_client = browser()
                rate_email = f"rate-{marker}@example.com"
                for _ in range(settings.human_challenge_rate_limit):
                    assert issue(rate_client, rate_email).status_code == 200
                result = issue(rate_client, rate_email)
                check(result.status_code == 429 and result.headers.get("retry-after") == "60", "挑战申请次数受到限流")
                # 分别检查两条限流维度，不能只验证同一邮箱和同一浏览器组合。
                browser_limited = browser()
                for number in range(settings.human_challenge_rate_limit):
                    assert issue(browser_limited, f"browser-rate-{number}-{marker}@example.com").status_code == 200
                check(
                    issue(browser_limited, f"browser-rate-extra-{marker}@example.com").status_code == 429,
                    "更换邮箱不能绕过浏览器挑战限流",
                )
                account_limited = f"account-rate-{marker}@example.com"
                for _ in range(settings.human_challenge_rate_limit):
                    assert issue(browser(), account_limited).status_code == 200
                check(issue(browser(), account_limited).status_code == 429, "更换浏览器不能绕过邮箱挑战限流")
                with patch.object(
                    challenge_service, "create_human_challenge", side_effect=RedisConnectionError("simulated outage")
                ):
                    check(issue(second).status_code == 503, "Redis 故障不降级绕过验证")
            finally:
                outer.rollback()
        with Session(engine) as session:
            count = session.scalar(select(func.count()).select_from(User).where(User.id == user_id))
            check(count == 0, "测试用户已回滚")
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        try:
            if keys:
                redis_client.delete(*keys)
        finally:
            engine.dispose()
    print(f"滑块验证通过：{checked} 项；未发送邮件，数据库和本轮 Redis 测试数据已清理。")


if __name__ == "__main__":
    main()
