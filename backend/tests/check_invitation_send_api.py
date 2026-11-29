"""发送邀请接口验证：真实数据库与 Redis，模拟邮件，测试数据回滚。

不验证真实邮件送达或多连接并发。
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.utils.security import hash_password, invitation_token_digest
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db.session import engine, get_db
from app.integrations import email as mailer
from app.integrations.exceptions import MailDeliveryError
from app.main import app
from app.modules.auth.models.user import User
from app.modules.auth.repositories.sessions import create_session, delete_session, get_session
from app.modules.workspaces.models.invitation import Invitation
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    settings = get_settings()
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    emails = {role: f"send-{uid.hex}@example.com" for role, uid in users.items()}
    wid, archived = uuid4(), uuid4()
    spaces = [wid, archived]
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

            def count():
                with db() as session:
                    return session.scalar(
                        select(func.count()).select_from(Invitation).where(Invitation.workspace_id.in_(spaces))
                    )

            try:
                with db() as session:
                    with session.begin():
                        hashed = hash_password("Test-password-2026!")
                        for role, uid in users.items():
                            session.add(User(id=uid, email=emails[role], password_hash=hashed, status="active"))
                        session.flush()
                        for space in spaces:
                            session.add(
                                Workspace(
                                    id=space,
                                    name="发送邀请测试",
                                    owner_id=users["owner"],
                                    status="archived" if space == archived else "active",
                                )
                            )
                        session.flush()
                        for role in ("owner", "admin", "member", "removed"):
                            session.add(
                                Membership(
                                    workspace_id=wid,
                                    user_id=users[role],
                                    role="member" if role == "removed" else role,
                                    status="removed" if role == "removed" else "active",
                                )
                            )
                        session.add(Membership(workspace_id=archived, user_id=users["owner"], role="owner"))
                app.dependency_overrides[get_db] = isolated_db
                for role, uid in users.items():
                    tokens[role] = create_session(redis_client, uid, 1, ttl_seconds=300)

                # 邮件函数被替换；SMTP 额外拦截，防止误触真实发送。
                with (
                    patch.object(mailer.smtplib, "SMTP_SSL", side_effect=AssertionError("禁止真实邮件")),
                    patch.object(mailer, "send_workspace_invitation") as send,
                    TestClient(app) as client,
                ):

                    def login(role):
                        client.cookies.clear()
                        client.headers.pop("X-CSRF-Token", None)
                        client.headers.pop("Origin", None)
                        if role is not None:
                            client.cookies.set(settings.session_cookie_name, tokens[role], path=settings.cookie_path)
                            stored = get_session(redis_client, tokens[role])
                            assert stored is not None
                            client.headers.update(
                                {"Origin": settings.trusted_origins[0], "X-CSRF-Token": stored.csrf_token}
                            )

                    def post(data=None, space=wid):
                        return client.post(
                            f"/api/v1/workspaces/{space}/members",
                            json=data if data is not None else {"email": f"new-{uuid4().hex}@example.com"},
                        )

                    def reject(code, label, data=None, space=wid):
                        before, calls = count(), send.call_count
                        response = post(data, space)
                        check(
                            response.status_code == code and count() == before and send.call_count == calls,
                            f"{label}，不写邀请、不发邮件（HTTP {response.status_code}）",
                        )

                    login(None)
                    reject(401, "未登录拒绝")
                    login("owner")
                    client.headers.pop("X-CSRF-Token")
                    reject(403, "缺少 CSRF 拒绝")
                    client.headers["X-CSRF-Token"] = "invalid"
                    reject(403, "错误 CSRF 拒绝")
                    login("owner")
                    client.headers["Origin"] = "https://untrusted.invalid"
                    reject(403, "不可信来源拒绝")
                    for role, code in [("member", 403), ("removed", 404), ("outsider", 404)]:
                        login(role)
                        reject(code, f"{role} 无权邀请")
                    login("owner")
                    reject(404, "已归档空间拒绝", space=archived)
                    reject(404, "不存在空间拒绝", space=uuid4())
                    reject(422, "邮箱格式错误", {"email": "invalid"})
                    reject(422, "不能邀请所有者", {"email": "valid@example.com", "role": "owner"})
                    for field in ("invited_by", "workspace_id"):
                        reject(422, f"拒绝额外字段 {field}", {"email": "valid@example.com", field: str(uuid4())})
                    reject(409, "已有成员拒绝重复邀请", {"email": emails["member"].upper()})
                    login("admin")
                    reject(403, "管理员不能邀请管理员", {"email": "valid@example.com", "role": "admin"})

                    login("owner")
                    email = f"NEW-{uuid4().hex}@EXAMPLE.COM"
                    before, calls, start = count(), send.call_count, datetime.now(UTC)
                    response = post({"email": email})
                    end = datetime.now(UTC)
                    check(
                        response.status_code == 201 and count() == before + 1 and send.call_count == calls + 1,
                        f"所有者创建邀请并调用邮件出口（HTTP {response.status_code}）",
                    )
                    body = response.json()
                    check(body["email"] == email.lower() and body["role"] == "member", "邮箱规范化且默认普通成员")
                    check(response.headers.get("Cache-Control") == "no-store", "成功响应禁止缓存")
                    check(
                        set(body) == {"id", "workspace_id", "email", "role", "expires_at", "accepted_at", "created_at"},
                        "响应不返回凭证或摘要字段",
                    )
                    call = send.call_args
                    prefix = str(settings.frontend_base_url).rstrip("/") + "/invitations/"
                    link = call.kwargs["invitation_url"]
                    check(call.args == (email.lower(),) and link.startswith(prefix), "邮件收件人与配置的前端链接正确")
                    raw_token = link.removeprefix(prefix)
                    check(len(raw_token) == 43 and raw_token not in response.text, "原始凭证只进入邮件链接")
                    with db() as session:
                        stored = session.get(Invitation, UUID(body["id"]))
                        check(
                            stored.token_digest == invitation_token_digest(raw_token)
                            and stored.invited_by == users["owner"],
                            "摘要匹配凭证，邀请人来自登录身份",
                        )
                        check(
                            start + timedelta(seconds=settings.invitation_ttl_seconds)
                            <= stored.expires_at
                            <= end + timedelta(seconds=settings.invitation_ttl_seconds)
                            and call.kwargs["expires_at"] == stored.expires_at,
                            "邮件与数据库有效期一致，按配置秒数计算",
                        )
                    response = post({"email": f"admin-{uuid4().hex}@example.com", "role": "admin"})
                    check(response.status_code == 201 and response.json()["role"] == "admin", "所有者可以邀请管理员")
                    login("admin")
                    check(post().status_code == 201, "管理员可以邀请普通成员")
                    login("owner")
                    check(post({"email": emails["removed"]}).status_code == 201, "已移除成员允许重新邀请")
                    with db() as session:
                        check(
                            session.get(Membership, (wid, users["removed"])).status == "removed",
                            "邀请发送后不会提前恢复成员",
                        )

                    failed_email = f"failed-{uuid4().hex}@example.com"
                    before = count()
                    send.side_effect = MailDeliveryError("模拟邮件失败")
                    response = post({"email": failed_email})
                    check(
                        response.status_code == 503
                        and "邀请已保存" in response.json()["detail"]
                        and "验证码" not in response.json()["detail"],
                        "邮件失败返回邀请专属 503 提示",
                    )
                    check(response.headers.get("Cache-Control") == "no-store", "邮件失败响应禁止缓存")
                    after = count()
                    with db() as session:
                        failed = session.scalar(
                            select(Invitation).where(Invitation.workspace_id == wid, Invitation.email == failed_email)
                        )
                        check(
                            after == before + 1 and failed is not None and failed.accepted_at is None,
                            "邮件失败保留已保存的未接受邀请",
                        )
                    send.side_effect = None
                    check(post().status_code == 201, "邮件出口恢复后可以正常发送新邀请")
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
            session.scalar(select(func.count()).select_from(Workspace).where(Workspace.id.in_(spaces))),
            session.scalar(select(func.count()).select_from(Membership).where(Membership.workspace_id.in_(spaces))),
            session.scalar(select(func.count()).select_from(Invitation).where(Invitation.workspace_id.in_(spaces))),
        ]
        check(all(value == 0 for value in remaining), "数据库测试数据全部回滚")
    check(all(get_session(redis_client, token) is None for token in tokens.values()), "Redis 测试会话全部清理")
    print(f"发送邀请 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
