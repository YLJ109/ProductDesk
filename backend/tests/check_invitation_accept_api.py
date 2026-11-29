"""接受邀请 HTTP 回归：真实 PostgreSQL/Redis，保存点回滚，不发送邮件。

覆盖认证、CSRF、异常响应与加入后的权限；不验证多连接并发。
"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils.security import generate_invitation_token, hash_password, invitation_token_digest
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.main import app
from app.modules.auth.models.user import User
from app.modules.auth.repositories.sessions import create_session, delete_session, get_session
from app.modules.workspaces.models.invitation import Invitation
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    settings = get_settings()
    users = {name: uuid4() for name in ("owner", "target", "wrong")}
    wid = uuid4()
    emails = {name: f"invite-api-{uid.hex}@example.com" for name, uid in users.items()}
    tokens = {}
    previous = app.dependency_overrides.copy()
    checked = 0

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            outer = connection.begin()

            def db():
                return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

            def isolated_db():
                with db() as session:
                    yield session

            def invitation(*, expired=False, role="member"):
                token = generate_invitation_token()
                with db() as session:
                    with session.begin():
                        record = Invitation(
                            workspace_id=wid,
                            email=emails["target"],
                            role=role,
                            token_digest=invitation_token_digest(token),
                            invited_by=users["owner"],
                            expires_at=datetime.now(UTC) + timedelta(seconds=-60 if expired else 600),
                        )
                        session.add(record)
                        session.flush()
                        iid = record.id
                return token, iid

            def unchanged(iid):
                with db() as session:
                    return (
                        session.get(Invitation, iid).accepted_at is None
                        and session.get(Membership, (wid, users["target"])) is None
                    )

            try:
                with db() as session:
                    with session.begin():
                        password_hash = hash_password("Test-password-2026!")
                        for name, uid in users.items():
                            session.add(User(id=uid, email=emails[name], password_hash=password_hash, status="active"))
                        session.flush()
                        session.add(Workspace(id=wid, name="邀请接口测试", owner_id=users["owner"]))
                        session.flush()
                        session.add(Membership(workspace_id=wid, user_id=users["owner"], role="owner"))

                app.dependency_overrides[get_db] = isolated_db
                for name, uid in users.items():
                    tokens[name] = create_session(redis_client, uid, 1, ttl_seconds=300)
                token, iid = invitation()
                url = f"/api/v1/invitations/{token}/accept"
                products = f"/api/v1/workspaces/{wid}/products"

                with TestClient(app) as client:

                    def login(name):
                        client.cookies.clear()
                        client.cookies.set(settings.session_cookie_name, tokens[name], path=settings.cookie_path)
                        stored = get_session(redis_client, tokens[name])
                        assert stored is not None
                        client.headers.update(
                            {"Origin": settings.trusted_origins[0], "X-CSRF-Token": stored.csrf_token}
                        )

                    check(client.post(url).status_code == 401, "未登录接受邀请返回 401")
                    check(unchanged(iid), "未登录请求不消费邀请或创建成员")
                    login("target")
                    check(client.get(products).status_code == 404, "接受前不能访问目标空间产品")
                    client.headers.pop("X-CSRF-Token")
                    check(client.post(url).status_code == 403, "缺少 CSRF Token 被拒绝")
                    client.headers["X-CSRF-Token"] = "invalid"
                    check(client.post(url).status_code == 403, "错误 CSRF Token 被拒绝")
                    login("target")
                    client.headers["Origin"] = "https://untrusted.invalid"
                    check(client.post(url).status_code == 403, "不可信来源被拒绝")
                    check(unchanged(iid), "CSRF 与来源拒绝不消费邀请或创建成员")

                    login("wrong")
                    response = client.post(url, json={"user_id": str(users["target"])})
                    check(
                        response.status_code == 403 and response.json() == {"detail": "请使用受邀邮箱登录后接受邀请"},
                        "错误邮箱返回 403，提交 user_id 不能冒用身份",
                    )
                    check(response.headers.get("Cache-Control") == "no-store", "邮箱错误响应禁止缓存")
                    check(
                        emails["target"] not in response.text and unchanged(iid),
                        "错误邮箱响应不泄露受邀邮箱且不修改记录",
                    )

                    login("target")
                    expired_token, expired_id = invitation(expired=True)
                    invalid_message = {"detail": "邀请已失效，请联系管理员重新邀请"}
                    response = client.post(f"/api/v1/invitations/{expired_token}/accept")
                    check(
                        response.status_code == 400 and response.json() == invalid_message and unchanged(expired_id),
                        "过期邀请返回 400，不建立成员关系",
                    )
                    response = client.post(f"/api/v1/invitations/{generate_invitation_token()}/accept")
                    check(
                        response.status_code == 400 and response.json() == invalid_message, "不存在的邀请统一返回 400"
                    )
                    response = client.post("/api/v1/invitations/short/accept")
                    check(
                        response.status_code == 400 and response.headers.get("Cache-Control") == "no-store",
                        "格式错误凭证返回 400 且禁止缓存",
                    )

                    response = client.post(url)
                    check(
                        response.status_code == 200, f"正确身份和 CSRF 可接受邀请（实际 HTTP {response.status_code}）"
                    )
                    body = response.json()
                    check(
                        body["id"] == str(iid)
                        and body["workspace_id"] == str(wid)
                        and body["role"] == "member"
                        and body["accepted_at"] is not None,
                        "响应包含正确邀请信息和接受时间",
                    )
                    check(
                        set(body) == {"id", "workspace_id", "email", "role", "expires_at", "accepted_at", "created_at"},
                        "响应只包含约定字段，不返回凭证或摘要",
                    )
                    check(response.headers.get("Cache-Control") == "no-store", "成功响应禁止缓存")
                    with db() as session:
                        member = session.get(Membership, (wid, users["target"]))
                        accepted = session.get(Invitation, iid).accepted_at
                        check(
                            member is not None
                            and member.role == "member"
                            and member.status == "active"
                            and accepted is not None,
                            "数据库成员与邀请接受状态一同生效",
                        )
                    response = client.get(products)
                    check(
                        response.status_code == 200 and response.json()["total"] == 0,
                        "接受后原登录会话立即可以读取空间产品",
                    )
                    check(
                        client.post(products, json={"sku": "DENIED", "name": "不应创建"}).status_code == 403,
                        "以普通成员加入后仍不能创建产品",
                    )
                    response = client.get("/api/v1/workspaces")
                    check(
                        response.status_code == 200 and str(wid) in {row["id"] for row in response.json()},
                        "新空间立即出现在当前用户空间列表",
                    )
                    response = client.post(url)
                    check(
                        response.status_code == 400 and response.json() == invalid_message, "重复接受同一邀请返回 400"
                    )
                    another, another_id = invitation(role="admin")
                    response = client.post(f"/api/v1/invitations/{another}/accept")
                    check(
                        response.status_code == 409 and response.json() == {"detail": "该用户已经是空间成员"},
                        "已有成员接受另一邀请返回 409",
                    )
                    check(response.headers.get("Cache-Control") == "no-store", "成员冲突响应禁止缓存")
                    with db() as session:
                        member = session.get(Membership, (wid, users["target"]))
                        check(
                            member.role == "member" and session.get(Invitation, another_id).accepted_at is None,
                            "冲突不会提升原成员权限或消费新邀请",
                        )
                    login("wrong")
                    check(client.get(products).status_code == 404, "其他账号仍然不能访问该空间")
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        for token in tokens.values():
            delete_session(redis_client, token)

    with Session(engine) as session:
        remaining = [
            session.scalar(select(func.count()).select_from(User).where(User.id.in_(list(users.values())))),
            session.scalar(select(func.count()).select_from(Workspace).where(Workspace.id == wid)),
            session.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id == wid)),
            session.scalar(select(func.count()).select_from(Invitation).where(Invitation.workspace_id == wid)),
        ]
        check(all(value == 0 for value in remaining), "数据库测试数据全部回滚")
    check(all(get_session(redis_client, token) is None for token in tokens.values()), "Redis 测试会话全部清理")
    print(f"接受邀请 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
