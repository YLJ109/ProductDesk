"""密码登录 HTTP 验证：真实 PostgreSQL/Redis，测试数据回滚，不发送邮件。"""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils.security import hash_password
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.main import app
from app.modules.auth.models.user import User
from app.modules.auth.repositories import passwords as passwords_repository
from app.modules.auth.repositories import sessions as sessions_repository
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    email = f"password-api-{uuid4().hex}@example.com"
    password = "Check-password-2026!"
    user_id = uuid4()
    workspace_id = uuid4()
    keys = {passwords_repository.password_failures_key(email)}
    previous = app.dependency_overrides.copy()
    checked = 0

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            # 每个请求独立 Session，业务提交只释放保存点，最外层最终回滚。
            outer = connection.begin()

            def isolated_db():
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    yield session

            app.dependency_overrides[get_db] = isolated_db
            try:
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    with session.begin():
                        session.add(User(id=user_id, email=email, password_hash=hash_password(password)))
                        session.flush()
                        session.add(Workspace(id=workspace_id, name="认证回归测试", owner_id=user_id, status="active"))
                        session.flush()
                        session.add(
                            Membership(workspace_id=workspace_id, user_id=user_id, role="owner", status="active")
                        )

                with TestClient(app) as client:
                    base = "/api/v1/auth"
                    client.headers["Origin"] = get_settings().trusted_origins[0]

                    def login(supplied: str = password, csrf: str | None = None):
                        headers = {} if csrf is None else {"X-CSRF-Token": csrf}
                        response = client.post(
                            base + "/login/password", json={"email": email, "password": supplied}, headers=headers
                        )
                        # 即便后续断言失败，也清理本次响应签发的会话。
                        token = response.cookies.get(get_settings().session_cookie_name)
                        if token:
                            keys.add(sessions_repository.session_key(token))
                        return response

                    check(client.get(base + "/me").status_code == 401, "未登录时身份查询拒绝")
                    check(login().status_code == 403, "缺少预登录 Token 时拒绝密码登录")
                    check(
                        passwords_repository.get_password_failures(redis_client, email) == 0, "CSRF 拒绝不计为密码错误"
                    )

                    prelogin = client.get(base + "/prelogin/csrf")
                    cookie = prelogin.cookies.get(get_settings().prelogin_cookie_name)
                    # Cookie 名误写为正式会话名时也清理临时数据，断言仍严格检查正确名称。
                    cleanup_cookie = cookie or prelogin.cookies.get(get_settings().session_cookie_name)
                    if cleanup_cookie:
                        keys.add(sessions_repository.prelogin_key(cleanup_cookie))
                    check(prelogin.status_code == 200 and bool(cookie), "未登录可取得预登录 Cookie 与 Token")
                    csrf = prelogin.json()["csrf_token"]
                    check(login(csrf="x" * 43).status_code == 403, "错误预登录 Token 被拒绝")

                    response = login("Wrong-password-2026!", csrf)
                    check(
                        response.status_code == 401 and response.json()["detail"] == "邮箱或密码错误",
                        "错误密码返回统一提示",
                    )
                    check(get_settings().session_cookie_name not in response.cookies, "错误密码不签发登录 Cookie")

                    response = login(csrf=csrf)
                    first_token = response.cookies.get(get_settings().session_cookie_name)
                    check(
                        response.status_code == 200
                        and response.json() == {"needs_password": False, "setup_ticket": None},
                        "正确密码登录成功",
                    )
                    check(
                        bool(first_token) and "httponly" in response.headers.get("set-cookie", "").lower(),
                        "登录 Cookie 包含 HttpOnly",
                    )
                    check(response.headers.get("cache-control") == "no-store", "登录响应禁止缓存")
                    check(
                        passwords_repository.get_password_failures(redis_client, email) == 0, "密码登录成功清除失败计数"
                    )
                    me = client.get(base + "/me")
                    check(me.status_code == 200 and me.json()["id"] == str(user_id), "新会话可查询正确身份")
                    products_response = client.get(f"/api/v1/workspaces/{workspace_id}/products")
                    check(
                        products_response.status_code == 200,
                        f"密码登录会话可访问受保护产品接口（实际状态 {products_response.status_code}）",
                    )

                    response = login(csrf=csrf)
                    second_token = response.cookies.get(get_settings().session_cookie_name)
                    check(
                        response.status_code == 200 and bool(second_token) and second_token != first_token,
                        "再次登录轮换当前浏览器会话",
                    )
                    check(sessions_repository.get_session(redis_client, first_token) is None, "旧会话已撤销")

                    for number in (1, 2, 3):
                        response = login("Wrong-password-2026!", csrf)
                        check(response.status_code == (403 if number == 3 else 401), f"第 {number} 次密码失败状态正确")
                    check(
                        response.json()["detail"]["code"] == "human_verification_required",
                        "第三次失败返回稳定人机验证标识",
                    )
                    response = login(csrf=csrf)
                    check(
                        response.status_code == 403 and get_settings().session_cookie_name not in response.cookies,
                        "达到限制后正确密码也不能绕过验证",
                    )

                    # 退出必须使用正式登录会话的 Token，而不是预登录 Token。
                    session_csrf = client.get(base + "/csrf").json()["csrf_token"]
                    check(client.delete(base + "/session").status_code == 403, "退出缺少正式 Token 被拒绝")
                    check(
                        client.delete(base + "/session", headers={"X-CSRF-Token": session_csrf}).status_code == 204,
                        "带正式 Token 退出成功",
                    )
                    check(sessions_repository.get_session(redis_client, second_token) is None, "退出撤销服务端会话")
                    check(
                        client.get(base + "/me").status_code == 401
                        and client.get(f"/api/v1/workspaces/{workspace_id}/products").status_code == 401,
                        "退出后身份和产品查询均拒绝",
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

    print(f"密码登录 HTTP 验证通过：{checked} 项；不包含浏览器交互、真实并发或人机验证服务。")


if __name__ == "__main__":
    main()
