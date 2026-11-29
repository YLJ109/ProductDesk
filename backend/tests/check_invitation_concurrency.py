"""邀请并发验证：独立连接、真实提交、按随机编号清理；不发送邮件。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.common.utils.security import generate_invitation_token, hash_password, invitation_token_digest
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.workspaces.exceptions import InvitationInvalidError, WorkspaceMemberAlreadyExistsError
from app.modules.workspaces.models.invitation import Invitation
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace
from app.modules.workspaces.repositories import workspace as repository
from app.modules.workspaces.services.invitation import accept_invitation


def main() -> None:
    checked = 0
    user_ids, space_ids, invitation_ids = [], [], []
    password = hash_password("Test-password-2026!")

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def fixture(two_invitations):
        owner, target, wid = uuid4(), uuid4(), uuid4()
        user_ids.extend([owner, target])
        space_ids.append(wid)
        tokens = [generate_invitation_token() for _ in range(2 if two_invitations else 1)]
        with Session(engine) as session, session.begin():
            session.add_all(
                [
                    User(id=uid, email=f"concurrency-{uid.hex}@example.com", password_hash=password, status="active")
                    for uid in (owner, target)
                ]
            )
            session.flush()
            session.add(Workspace(id=wid, name="邀请并发测试", owner_id=owner, status="active"))
            session.flush()
            session.add(Membership(workspace_id=wid, user_id=owner, role="owner", status="active"))
            for index, token in enumerate(tokens):
                iid = uuid4()
                invitation_ids.append(iid)
                session.add(
                    Invitation(
                        id=iid,
                        workspace_id=wid,
                        email=f"concurrency-{target.hex}@example.com",
                        role="member" if index == 0 else "admin",
                        invited_by=owner,
                        token_digest=invitation_token_digest(token),
                        expires_at=datetime.now(UTC) + timedelta(minutes=5),
                    )
                )
        return target, wid, tokens

    def race(target, tokens):
        barrier = Barrier(2, timeout=10)
        original_lock = repository.get_workspace_for_update

        def synchronized_lock(*args, **kwargs):
            # 两个事务都到达空间加锁位置后再竞争，不能在取得锁后等待屏障。
            barrier.wait()
            return original_lock(*args, **kwargs)

        def worker(token):
            with engine.connect() as connection:
                connection.execute(text("SET statement_timeout = '15000ms'"))
                connection.execute(text("SET lock_timeout = '10000ms'"))
                pid = connection.scalar(text("SELECT pg_backend_pid()"))
                connection.commit()
                try:
                    with Session(connection) as session:
                        try:
                            result = accept_invitation(session, token, user_id=target)
                            return "ok", result.role, pid
                        except InvitationInvalidError:
                            return "invalid", None, pid
                        except WorkspaceMemberAlreadyExistsError:
                            return "already", None, pid
                finally:
                    connection.rollback()
                    connection.execute(text("RESET statement_timeout"))
                    connection.execute(text("RESET lock_timeout"))
                    connection.commit()

        with patch.object(repository, "get_workspace_for_update", side_effect=synchronized_lock):
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [executor.submit(worker, token) for token in tokens]
                return [future.result(timeout=25) for future in futures]

    try:
        for distinct in (False, True):
            target, wid, tokens = fixture(distinct)
            results = race(target, tokens if distinct else tokens * 2)
            label = "不同邀请" if distinct else "同一邀请"
            check(len({result[2] for result in results}) == 2, f"{label}使用两个独立 PostgreSQL 连接")
            check(
                sorted(result[0] for result in results) == (["already", "ok"] if distinct else ["invalid", "ok"]),
                f"{label}并发接受只有一次成功，另一次按业务规则拒绝",
            )
            winning_role = next(result[1] for result in results if result[0] == "ok")
            with Session(engine) as session:
                members = list(
                    session.scalars(
                        select(Membership).where(Membership.workspace_id == wid, Membership.user_id == target)
                    )
                )
                check(len(members) == 1 and members[0].status == "active", f"{label}仅产生一条有效成员关系")
                check(members[0].role == winning_role, f"{label}失败请求没有覆盖成功请求的角色")
                invitations = list(session.scalars(select(Invitation).where(Invitation.workspace_id == wid)))
                check(
                    sum(item.accepted_at is not None for item in invitations) == 1, f"{label}仅一条邀请被标记为已接受"
                )
    finally:
        # 多连接需要可见的已提交数据，不能使用单连接外层回滚。
        # 清理严格限定本轮生成的 UUID，按外键依赖顺序执行。
        with Session(engine) as session, session.begin():
            session.execute(delete(Invitation).where(Invitation.id.in_(invitation_ids)))
            session.execute(delete(Membership).where(Membership.workspace_id.in_(space_ids)))
            session.execute(delete(Workspace).where(Workspace.id.in_(space_ids)))
            session.execute(delete(User).where(User.id.in_(user_ids)))

    with Session(engine) as session:
        remaining = [
            session.scalar(select(func.count()).select_from(model).where(column.in_(ids)))
            for model, column, ids in (
                (Invitation, Invitation.id, invitation_ids),
                (Membership, Membership.workspace_id, space_ids),
                (Workspace, Workspace.id, space_ids),
                (User, User.id, user_ids),
            )
        ]
        check(all(count == 0 for count in remaining), "本轮临时账号、空间、成员和邀请全部清理")
    print(f"邀请并发验证通过：{checked} 项")


if __name__ == "__main__":
    main()
