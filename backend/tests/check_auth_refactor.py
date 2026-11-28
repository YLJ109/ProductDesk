"""认证重构行为回归：真实 PostgreSQL/Redis，邮件出口替换，不实际发信。

数据库使用保存点，测试结束回滚；不证明独立连接提交或真实并发。
"""

from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.integrations import email as mailer
from app.common.utils.security import verify_password
from app.db.session import engine
from app.db.session import get_db
from app.integrations.exceptions import MailDeliveryError
from app.main import app
from app.modules.auth.models.user import User
from app.core.redis_client import redis_client
from app.modules.auth.repositories import codes as codes_repository
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.auth.repositories.passwords import create_setup_ticket, setup_ticket_key
from app.modules.auth.repositories.sessions import session_key


def main() -> None:
    email = f"refactor-{uuid4().hex}@example.com"
    keys = {
        codes_repository.cooldown_key(email),
        codes_repository.challenge_key(email),
        codes_repository.attempts_key(email),
    }
    sent = []
    checked = 0
    headers = {"Origin": "http://localhost:5173"}

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with engine.connect() as connection:
        outer = connection.begin()

        def isolated_db():
            with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                yield session

        previous = app.dependency_overrides.copy()
        app.dependency_overrides[get_db] = isolated_db
        try:
            with (
                TestClient(app) as client,
                patch.object(
                    mailer,
                    "send_verification_code",
                    side_effect=lambda target, code, **kwargs: sent.append((target, code)),
                ),
            ):
                base = "/api/v1/auth"
                prelogin = client.get(base + "/prelogin/csrf", headers=headers)
                assert prelogin.status_code == 200
                keys.add(sessions_repository.prelogin_key(client.cookies[get_settings().prelogin_cookie_name]))
                headers["X-CSRF-Token"] = prelogin.json()["csrf_token"]
                client.headers.update(headers)
                preflight = client.options(
                    base + "/login/code",
                    headers={
                        **headers,
                        "Access-Control-Request-Method": "POST",
                        "Access-Control-Request-Headers": "content-type",
                    },
                )
                check(
                    preflight.status_code == 200
                    and preflight.headers.get("access-control-allow-origin") == headers["Origin"]
                    and preflight.headers.get("access-control-allow-credentials") == "true",
                    "CORS accepts configured frontend with credentials",
                )
                check(
                    client.options(
                        base + "/login/code",
                        headers={"Origin": "https://untrusted.example", "Access-Control-Request-Method": "POST"},
                    ).status_code
                    == 400,
                    "CORS rejects untrusted preflight",
                )
                response = client.get(base + "/me")
                check(
                    response.status_code == 401 and response.json()["detail"] == "未登录", "anonymous identity contract"
                )
                check(client.post(base + "/code", json={"email": "bad"}).status_code == 422, "invalid email")
                check(
                    client.post(base + "/code", json={"email": email.upper()}).status_code == 200
                    and sent[-1][0] == email,
                    "send code and normalize email",
                )
                response = client.post(base + "/code", json={"email": email})
                check(
                    response.status_code == 429 and response.headers.get("retry-after") == "60" and len(sent) == 1,
                    "cooldown contract",
                )
                code = sent[-1][1]
                payload = {"email": email, "code": code}
                check(
                    client.post(
                        base + "/login/code", json=payload, headers={"Origin": "https://untrusted.example"}
                    ).status_code
                    == 403,
                    "untrusted login origin",
                )
                wrong = "000000" if code != "000000" else "000001"
                check(
                    client.post(base + "/login/code", json={"email": email, "code": wrong}, headers=headers).status_code
                    == 400,
                    "wrong code",
                )
                response = client.post(base + "/login/code", json=payload, headers=headers)
                check(
                    response.status_code == 200 and response.json()["needs_password"], "new account requires password"
                )
                ticket = response.json()["setup_ticket"]
                keys.add(setup_ticket_key(ticket))
                check(
                    response.headers.get("cache-control") == "no-store"
                    and client.cookies.get(get_settings().session_cookie_name) is None,
                    "setup response not cached and not authenticated",
                )
                check(
                    client.post(base + "/login/code", json=payload, headers=headers).status_code == 400, "code one use"
                )
                setup = {"ticket": ticket, "password": "12345678"}
                check(
                    client.post(base + "/password/setup", json=setup, headers=headers).status_code == 422
                    and redis_client.exists(setup_ticket_key(ticket)),
                    "password rules preserve ticket",
                )
                setup["password"] = "ProductDesk-2026"
                response = client.post(base + "/password/setup", json=setup, headers=headers)
                token = client.cookies.get(get_settings().session_cookie_name)
                if token:
                    keys.add(session_key(token))
                check(
                    response.status_code == 200
                    and response.json() == {"needs_password": False, "setup_ticket": None}
                    and bool(token),
                    "setup creates login session",
                )
                cookie = response.headers.get("set-cookie", "").lower()
                check(
                    "httponly" in cookie
                    and "samesite=lax" in cookie
                    and "path=/api/v1" in cookie
                    and f"max-age={get_settings().session_ttl_seconds}" in cookie,
                    "cookie contract",
                )
                response = client.get(base + "/me")
                check(
                    response.status_code == 200
                    and set(response.json()) == {"id", "email"}
                    and response.json()["email"] == email,
                    "identity response only exposes public fields",
                )
                check(response.headers.get("cache-control") == "no-store", "identity no cache")
                check(
                    client.post(base + "/password/setup", json=setup, headers=headers).status_code == 400,
                    "setup ticket one use",
                )

                stored_hash = connection.scalar(select(User.password_hash).where(User.email == email))
                check(verify_password(setup["password"], stored_hash), "stored Argon2 password remains valid")
                user_id = connection.scalar(select(User.id).where(User.email == email))
                another_ticket = create_setup_ticket(redis_client, user_id)
                keys.add(setup_ticket_key(another_ticket))
                check(
                    client.post(
                        base + "/password/setup",
                        json={"ticket": another_ticket, "password": "Another-pass-2026"},
                        headers=headers,
                    ).status_code
                    == 403,
                    "cannot overwrite established password",
                )

                redis_client.delete(codes_repository.cooldown_key(email))
                check(client.post(base + "/code", json={"email": email}).status_code == 200, "another login challenge")
                response = client.post(
                    base + "/login/code", json={"email": email, "code": sent[-1][1]}, headers=headers
                )
                new_token = client.cookies.get(get_settings().session_cookie_name)
                if new_token:
                    keys.add(session_key(new_token))
                check(
                    response.status_code == 200 and not response.json()["needs_password"] and new_token != token,
                    "existing user signs in without setup",
                )
                check(redis_client.get(session_key(token)) is None, "replaced session removed")

                connection.execute(update(User).where(User.id == user_id).values(status="disabled"))
                check(client.get(base + "/me").status_code == 401, "disabled account rejected")
                connection.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(status="active", session_version=User.session_version + 1)
                )
                check(client.get(base + "/me").status_code == 401, "changed version invalidates session")

                redis_client.delete(codes_repository.cooldown_key(email))
                with patch.object(
                    mailer, "send_verification_code", side_effect=MailDeliveryError("test transport failure")
                ):
                    check(
                        client.post(base + "/code", json={"email": email}).status_code == 503, "mail failure contract"
                    )
                check(
                    redis_client.get(codes_repository.challenge_key(email)) is None
                    and redis_client.exists(codes_repository.cooldown_key(email)),
                    "mail failure cleans challenge but preserves cooldown",
                )
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(previous)
            outer.rollback()
            try:
                redis_client.delete(*keys)
            finally:
                redis_client.close()
            check(connection.scalar(select(User.id).where(User.email == email)) is None, "test account rolled back")
    engine.dispose()
    print(f"All {checked} checks passed; no real email sent.")


if __name__ == "__main__":
    main()
