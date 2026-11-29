"""成员角色接口验证：真实数据库与 Redis；测试数据回滚，不发送邮件。"""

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
from app.modules.auth.repositories.sessions import create_session, delete_session, get_session
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    settings = get_settings()
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    active, archived, other = [uuid4() for _ in range(3)]
    space_ids = [active, archived, other]
    tokens = {}
    previous = app.dependency_overrides.copy()
    checked = 0

    def check(condition: bool, label: str) -> None:
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            outer = connection.begin()  # 外层事务兜底，结束后撤销所有测试数据。

            def isolated_db():
                with Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False) as session:
                    yield session

            try:
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    with session.begin():
                        password_hash = hash_password("Test-password-2026!")  # 正式会话要求账号已设置密码。
                        for uid in users.values():
                            session.add(
                                User(
                                    id=uid,
                                    email=f"members-{uid.hex}@example.com",
                                    password_hash=password_hash,
                                    status="active",
                                )
                            )
                        session.flush()
                        for wid in space_ids:
                            owner = users["outsider"] if wid == other else users["owner"]
                            session.add(
                                Workspace(
                                    id=wid,
                                    name="成员列表测试",
                                    owner_id=owner,
                                    status="archived" if wid == archived else "active",
                                )
                            )
                        session.flush()
                        for role in ("owner", "admin", "member", "removed"):
                            session.add(
                                Membership(
                                    workspace_id=active,
                                    user_id=users[role],
                                    role="member" if role == "removed" else role,
                                    status="removed" if role == "removed" else "active",
                                )
                            )
                        session.add(Membership(workspace_id=archived, user_id=users["owner"], role="owner"))
                        session.add(Membership(workspace_id=other, user_id=users["outsider"], role="owner"))

                app.dependency_overrides[get_db] = isolated_db
                for role, uid in users.items():
                    tokens[role] = create_session(redis_client, uid, 1, ttl_seconds=300)

                with TestClient(app) as client:
                    base = f"/api/v1/workspaces/{active}/members"

                    def login(role=None):
                        client.cookies.clear()
                        client.headers.pop("X-CSRF-Token", None)
                        client.headers["Origin"] = settings.trusted_origins[0]
                        if role is not None:
                            client.cookies.set(settings.session_cookie_name, tokens[role], path=settings.cookie_path)
                            stored = get_session(redis_client, tokens[role])
                            assert stored is not None
                            client.headers["X-CSRF-Token"] = stored.csrf_token

                    def change(actor="owner", target="member", role="admin", wid=active, extra=None):
                        login(actor)
                        target_id = users.get(target, target)
                        return client.patch(
                            f"/api/v1/workspaces/{wid}/members/{target_id}", json={"role": role, **(extra or {})}
                        )

                    check(change(None).status_code == 401, "未登录不能修改角色")
                    login("owner")
                    client.headers.pop("X-CSRF-Token")
                    check(
                        client.patch(f"{base}/{users['member']}", json={"role": "admin"}).status_code == 403,
                        "缺少 CSRF Token 时拒绝修改",
                    )
                    client.headers["X-CSRF-Token"] = "invalid"
                    check(
                        client.patch(f"{base}/{users['member']}", json={"role": "admin"}).status_code == 403,
                        "错误 CSRF Token 时拒绝修改",
                    )
                    login("owner")
                    client.headers["Origin"] = "https://untrusted.example"
                    check(
                        client.patch(f"{base}/{users['member']}", json={"role": "admin"}).status_code == 403,
                        "非信任来源不能修改角色",
                    )

                    for actor in ("admin", "member"):
                        check(change(actor).status_code == 403, f"{actor} 不能修改成员角色")
                    for actor in ("outsider", "removed"):
                        check(change(actor).status_code == 404, f"{actor} 无法访问目标空间")
                    response = change(target="owner", role="member")
                    check(
                        response.status_code == 403 and response.json() == {"detail": "不能移除空间所有者或修改其角色"},
                        "不能修改所有者角色",
                    )
                    for target in ("removed", "outsider", uuid4()):
                        response = change(target=target)
                        check(
                            response.status_code == 404 and response.json() == {"detail": "目标成员不存在或已被移除"},
                            "目标成员不存在、已移除或属于其他空间时拒绝修改",
                        )
                    for wid in (other, archived, uuid4()):
                        check(change(wid=wid).status_code == 404, "跨空间、归档空间和不存在的空间不能修改")
                    check(change(role="owner").status_code == 422, "不能通过请求体授予所有者角色")
                    check(change(extra={"user_id": str(users["owner"])}).status_code == 422, "拒绝客户端伪造操作者字段")

                    login("owner")
                    rows = client.get(base).json()
                    before = next(row for row in rows if row["user_id"] == str(users["member"]))
                    check({row["role"] for row in rows} == {"owner", "admin", "member"}, "被拒绝的操作没有改变原有角色")
                    login("member")
                    check(client.get(base).status_code == 403, "升级前普通成员不能查询成员列表")
                    response = change()
                    check(response.status_code == 200, f"所有者可升级成员为管理员（实际 HTTP {response.status_code}）")
                    expected = {**before, "role": "admin"}
                    check(response.json() == expected, "响应角色正确且邮箱、编号、加入时间保持不变")
                    login("member")
                    check(client.get(base).status_code == 200, "升级后原登录会话立即获得管理权限")
                    check(change().json() == expected, "重复设置相同角色保持结果一致")
                    response = change(role="member")
                    check(response.status_code == 200 and response.json() == before, "所有者可将管理员降回成员")
                    login("member")
                    check(client.get(base).status_code == 403, "降级后原登录会话立即失去管理权限")

                    # 模拟更新后的业务异常，确认事务不会留下部分修改。
                    from unittest.mock import patch

                    from app.modules.workspaces.repositories import workspace as repository

                    original_update = repository.update_member_role

                    def fail_after_update(*args, **kwargs):
                        original_update(*args, **kwargs)
                        raise RuntimeError("role-test-rollback")

                    try:
                        with patch.object(repository, "update_member_role", side_effect=fail_after_update):
                            change()
                    except RuntimeError as exc:
                        check(str(exc) == "role-test-rollback", "模拟更新后的异常已触发")
                    else:
                        raise AssertionError("模拟异常未触发")
                    login("owner")
                    rows = client.get(base).json()
                    check(
                        next(row for row in rows if row["user_id"] == str(users["member"])) == before,
                        "更新后异常会回滚角色变更",
                    )

                    response = client.options(
                        f"{base}/{users['member']}",
                        headers={
                            "Origin": settings.trusted_origins[0],
                            "Access-Control-Request-Method": "PATCH",
                            "Access-Control-Request-Headers": "content-type,x-csrf-token",
                        },
                    )
                    check(
                        response.status_code == 200
                        and "PATCH" in response.headers.get("access-control-allow-methods", ""),
                        "CORS 允许可信来源的 PATCH 预检",
                    )
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        for token in tokens.values():
            delete_session(redis_client, token)

    with Session(engine) as session:
        remaining_users = session.scalar(
            select(func.count()).select_from(User).where(User.id.in_(list(users.values())))
        )
        remaining_spaces = session.scalar(
            select(func.count()).select_from(Workspace).where(Workspace.id.in_(space_ids))
        )
        remaining_members = session.scalar(
            select(func.count()).select_from(Membership).where(Membership.workspace_id.in_(space_ids))
        )
        check(remaining_users == remaining_spaces == remaining_members == 0, "测试用户、空间和成员全部回滚")
    check(all(get_session(redis_client, token) is None for token in tokens.values()), "Redis 测试会话全部清理")
    print(f"工作空间角色 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
