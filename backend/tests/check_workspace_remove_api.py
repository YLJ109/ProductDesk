"""成员移除接口验证：真实数据库与 Redis；测试数据回滚，不发送邮件。"""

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

                    def remove(actor="owner", target="member", wid=active):
                        login(actor)
                        target_id = users.get(target, target)
                        return client.delete(f"/api/v1/workspaces/{wid}/members/{target_id}")

                    def snapshot():
                        with Session(connection, join_transaction_mode="create_savepoint") as session:
                            return {
                                (str(row.user_id), str(row.workspace_id)): (row.role, row.status, row.created_at)
                                for row in session.scalars(
                                    select(Membership).where(Membership.workspace_id.in_(space_ids))
                                )
                            }

                    before = snapshot()
                    check(remove(None).status_code == 401, "未登录不能移除成员")
                    login("owner")
                    client.headers.pop("X-CSRF-Token")
                    url = f"{base}/{users['member']}"
                    check(client.delete(url).status_code == 403, "缺少 CSRF Token 时拒绝移除")
                    client.headers["X-CSRF-Token"] = "invalid"
                    check(client.delete(url).status_code == 403, "错误 CSRF Token 时拒绝移除")
                    login("owner")
                    client.headers["Origin"] = "https://untrusted.example"
                    check(client.delete(url).status_code == 403, "不可信来源不能移除成员")
                    check(remove("member", "admin").status_code == 403, "普通成员不能移除管理员")
                    check(remove("member", "member").status_code == 403, "普通成员不能借移除接口自行退出")
                    check(remove("admin", "admin").status_code == 403, "管理员不能移除管理员，包括自己")
                    for actor in ("owner", "admin"):
                        response = remove(actor, "owner")
                        check(
                            response.status_code == 403
                            and response.json() == {"detail": "不能移除空间所有者或修改其角色"},
                            f"{actor} 不能移除所有者",
                        )
                    for actor in ("outsider", "removed"):
                        check(remove(actor).status_code == 404, "非有效成员不能访问空间")
                    for target in ("removed", "outsider", uuid4()):
                        response = remove(target=target)
                        check(
                            response.status_code == 404 and response.json() == {"detail": "目标成员不存在或已被移除"},
                            "无效或跨空间目标成员返回 404",
                        )
                    for wid in (other, archived, uuid4()):
                        check(remove(wid=wid).status_code == 404, "跨空间、归档或不存在空间不能移除成员")
                    check(remove(target="invalid-uuid").status_code == 422, "目标编号格式错误返回 422")
                    check(snapshot() == before, "所有被拒绝的操作都没有改变成员记录")

                    # 更新成功后人为触发异常，验证事务能撤销已执行的更新。
                    from unittest.mock import patch

                    from app.modules.workspaces.repositories import workspace as repository

                    original_remove = repository.remove_member

                    def fail_after_remove(*args, **kwargs):
                        original_remove(*args, **kwargs)
                        raise RuntimeError("remove-test-rollback")

                    try:
                        with patch.object(repository, "remove_member", side_effect=fail_after_remove):
                            remove()
                    except RuntimeError as exc:
                        check(str(exc) == "remove-test-rollback", "更新后的模拟异常已触发")
                    else:
                        raise AssertionError("模拟异常未触发")
                    check(snapshot() == before, "事务异常后成员状态完整回滚")

                    login("member")
                    products = f"/api/v1/workspaces/{active}/products"
                    check(client.get(products).status_code == 200, "移除前普通成员可读取空间产品")
                    response = remove("admin")
                    check(
                        response.status_code == 204 and response.content == b"", "管理员可移除普通成员，成功响应无正文"
                    )
                    check(response.headers.get("Cache-Control") == "no-store", "移除响应禁止缓存")
                    key = (str(users["member"]), str(active))
                    after = snapshot()
                    check(after[key] == ("member", "removed", before[key][2]), "软删除保留角色和加入时间，只修改状态")
                    check(
                        {k: v for k, v in after.items() if k != key} == {k: v for k, v in before.items() if k != key},
                        "其他空间和其他成员保持不变",
                    )
                    login("member")
                    check(client.get(products).status_code == 404, "被移除后原会话立即失去产品访问权限")
                    response = client.get("/api/v1/workspaces")
                    check(
                        response.status_code == 200 and all(row["id"] != str(active) for row in response.json()),
                        "被移除空间不再出现在自己的空间列表",
                    )
                    check(get_session(redis_client, tokens["member"]) is not None, "移除空间成员不删除全平台登录会话")
                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        user = session.get(User, users["member"])
                        check(user is not None and user.status == "active", "用户账号保留且仍为启用状态")
                    check(remove().status_code == 404, "重复移除已移除成员返回 404")

                    # 恢复测试成员，独立验证所有者移除普通成员的分支。
                    with Session(connection, join_transaction_mode="create_savepoint") as session:
                        with session.begin():
                            session.get(Membership, (active, users["member"])).status = "active"
                    check(remove().status_code == 204, "所有者可以移除普通成员")
                    check(remove(target="admin").status_code == 204, "所有者可以移除管理员")
                    login("admin")
                    check(client.get(base).status_code == 404, "被移除管理员的原会话立即失去管理权限")
                    login("owner")
                    response = client.get(base)
                    check(
                        response.status_code == 200
                        and [row["user_id"] for row in response.json()] == [str(users["owner"])],
                        "最终成员列表只保留所有者",
                    )
                    response = client.options(
                        url,
                        headers={
                            "Origin": settings.trusted_origins[0],
                            "Access-Control-Request-Method": "DELETE",
                            "Access-Control-Request-Headers": "x-csrf-token",
                        },
                    )
                    check(
                        response.status_code == 200
                        and "DELETE" in response.headers.get("access-control-allow-methods", ""),
                        "CORS 允许可信来源的 DELETE 预检",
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
    print(f"工作空间成员移除 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
