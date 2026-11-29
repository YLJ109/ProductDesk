"""重置密码 HTTP 验证：真实数据库/Redis，替换 SMTP，测试数据最终清理。"""

from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils import security
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.integrations import email as mailer
from app.main import app
from app.modules.auth.models.user import User
from app.modules.auth.repositories import codes as codes_repository
from app.modules.auth.repositories import passwords as passwords_repository
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    email = f"reset-api-{uuid4().hex}@example.com"
    old_password, new_password = "Old-password-2026!", "New-password-2026!"
    user_id = uuid4()
    workspace_id = uuid4()
    keys = {codes_repository.cooldown_key(email), passwords_repository.password_failures_key(email)}
    for purpose in ("login", "reset_password"):
        keys.update(
            (
                codes_repository.challenge_key(email, purpose=purpose),
                codes_repository.attempts_key(email, purpose=purpose),
            )
        )
    previous = app.dependency_overrides.copy()
    checked = 0

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            outer = connection.begin()

            def isolated_db():
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    yield session

            app.dependency_overrides[get_db] = isolated_db
            try:
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    with session.begin():
                        session.add(User(id=user_id, email=email, password_hash=security.hash_password(old_password)))
                        session.flush()
                        session.add(Workspace(id=workspace_id, name="认证回归测试", owner_id=user_id, status="active"))
                        session.flush()
                        session.add(
                            Membership(workspace_id=workspace_id, user_id=user_id, role="owner", status="active")
                        )

                with TestClient(app) as client, patch.object(mailer.smtplib, "SMTP_SSL") as smtp:
                    smtp.return_value.__enter__.return_value.send_message.return_value = {}
                    client.headers["Origin"] = get_settings().trusted_origins[0]
                    base = "/api/v1/auth"
                    payload = {"email": email, "code": "222222", "password": new_password}
                    check(
                        client.post(base + "/password/reset/code", json={"email": email}).status_code == 403,
                        "申请重置验证码要求预登录 CSRF",
                    )
                    check(
                        client.post(base + "/password/reset", json=payload).status_code == 403,
                        "提交重置要求预登录 CSRF",
                    )
                    check(not smtp.called, "CSRF 拒绝不会发送邮件")

                    prelogin = client.get(base + "/prelogin/csrf")
                    cookie = prelogin.cookies.get(get_settings().prelogin_cookie_name)
                    if cookie:
                        keys.add(sessions_repository.prelogin_key(cookie))
                    check(prelogin.status_code == 200 and bool(cookie), "获取预登录 Cookie 和 Token")
                    headers = {"X-CSRF-Token": prelogin.json()["csrf_token"]}

                    def login(password: str):
                        response = client.post(
                            base + "/login/password", json={"email": email, "password": password}, headers=headers
                        )
                        token = response.cookies.get(get_settings().session_cookie_name)
                        if token:
                            keys.add(sessions_repository.session_key(token))
                        return response

                    original = login(old_password)
                    check(original.status_code == 200, "重置前旧密码可登录")
                    old_token = original.cookies[get_settings().session_cookie_name]
                    with patch.object(security, "generate_code", return_value="222222"):
                        sent = client.post(base + "/password/reset/code", json={"email": email}, headers=headers)
                    check(sent.status_code == 200 and sent.json()["cooldown_seconds"] == 60, "申请重置验证码成功")
                    check(sent.headers.get("cache-control") == "no-store", "发送响应不缓存")
                    message = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
                    check("重置密码" in str(message["Subject"]), "HTTP 请求发送正确用途的邮件")
                    repeated = client.post(base + "/password/reset/code", json={"email": email}, headers=headers)
                    check(
                        repeated.status_code == 429 and repeated.headers.get("retry-after") == "60",
                        "重复申请受到发送冷却限制",
                    )
                    check(smtp.return_value.__enter__.return_value.send_message.call_count == 1, "冷却期间不重复发信")

                    codes_repository.save_code_digest(
                        redis_client, email, security.code_digest(email, "111111"), purpose="login"
                    )
                    bad_purpose = client.post(
                        base + "/password/reset", json={**payload, "code": "111111"}, headers=headers
                    )
                    check(bad_purpose.status_code == 400, "登录验证码不能通过重置接口")
                    weak = client.post(
                        base + "/password/reset", json={**payload, "password": "12345678"}, headers=headers
                    )
                    check(weak.status_code == 422, "弱新密码返回 422")
                    check(
                        redis_client.exists(codes_repository.challenge_key(email, purpose="reset_password")) == 1,
                        "弱密码不消耗重置验证码",
                    )
                    check(client.get(base + "/me").status_code == 200, "重置失败不撤销原登录会话")
                    check(
                        client.get(f"/api/v1/workspaces/{workspace_id}/products").status_code == 200,
                        "重置前原会话可访问所属空间产品",
                    )
                    passwords_repository.record_password_failure(redis_client, email, ttl_seconds=60)

                    result = client.post(base + "/password/reset", json=payload, headers=headers)
                    check(result.status_code == 200 and "message" in result.json(), "正确重置请求成功")
                    check(result.headers.get("cache-control") == "no-store", "重置响应禁止缓存")
                    check(get_settings().session_cookie_name not in result.cookies, "重置不自动签发新登录会话")
                    check(passwords_repository.get_password_failures(redis_client, email) == 0, "重置清除密码失败计数")
                    check(
                        client.get(base + "/me").status_code == 401
                        and client.get(f"/api/v1/workspaces/{workspace_id}/products").status_code == 401,
                        "重置后旧会话无法读取身份和产品",
                    )
                    check(
                        sessions_repository.get_session(redis_client, old_token) is not None,
                        "旧 Redis 记录保留但数据库版本已使其失效",
                    )
                    check(
                        client.post(base + "/password/reset", json=payload, headers=headers).status_code == 400,
                        "同一重置验证码不能重复消费",
                    )
                    check(login(old_password).status_code == 401, "重置后旧密码登录失败")
                    check(login(new_password).status_code == 200, "重置后新密码登录成功")
                    check(client.get(base + "/me").json().get("id") == str(user_id), "新登录会话对应原账号")

                    # 模拟密码已提交、Redis 清理失败：响应不能误称一定没有修改。
                    codes_repository.save_code_digest(
                        redis_client,
                        email,
                        security.code_digest(email, "333333", purpose="reset_password"),
                        purpose="reset_password",
                    )
                    with patch.object(
                        passwords_repository,
                        "clear_password_failures",
                        side_effect=RedisConnectionError("simulated cleanup failure"),
                    ):
                        uncertain = client.post(
                            base + "/password/reset",
                            json={**payload, "code": "333333", "password": old_password},
                            headers=headers,
                        )
                    check(
                        uncertain.status_code == 503 and "新密码登录" in uncertain.json()["detail"],
                        "提交后清理失败返回明确的不确定结果提示",
                    )
                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        with session.begin():
                            user = session.get(User, user_id)
                            check(
                                user.session_version == 3
                                and security.verify_password(old_password, user.password_hash),
                                "清理故障不会回滚已提交的密码和版本",
                            )
            finally:
                outer.rollback()

        with Session(engine) as session:
            count = session.scalar(select(func.count()).select_from(User).where(User.id == user_id))
            check(count == 0, "数据库测试账号已回滚")
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        try:
            redis_client.delete(*keys)
        finally:
            engine.dispose()
    print(f"密码重置 HTTP 验证通过：{checked} 项；未发送真实邮件，不包含浏览器交互或真实并发。")


if __name__ == "__main__":
    main()
