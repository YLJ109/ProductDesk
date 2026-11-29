"""任务查询接口：使用真实数据库和 Redis；测试记录回滚，会话清理。"""

from datetime import UTC, datetime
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
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.repositories.job import create_parse_job
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    checked = 0
    settings = get_settings()
    users = {role: uuid4() for role in ("owner", "admin", "member", "removed", "outsider")}
    spaces = [uuid4(), uuid4(), uuid4()]
    names = ("shared", "private", "other", "deleted", "archived", "mismatched")
    bases = {name: uuid4() for name in names}
    documents = {name: uuid4() for name in names}
    versions = {name: uuid4() for name in names}
    jobs = {}
    tokens = {}
    previous = app.dependency_overrides.copy()

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    try:
        with engine.connect() as connection:
            outer = connection.begin()  # 所有测试数据库操作最终统一回滚

            def db():
                return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

            def isolated_db():
                with db() as session:
                    yield session

            try:
                with db() as session, session.begin():
                    password = hash_password("Job-test-2026!")  # 已完成密码设置的测试账号，满足登录条件
                    session.add_all(
                        [
                            User(
                                id=uid, email=f"job-test-{uid.hex}@example.com", password_hash=password, status="active"
                            )
                            for uid in users.values()
                        ]
                    )
                    session.flush()
                    for i, wid in enumerate(spaces):
                        session.add(
                            Workspace(
                                id=wid,
                                name="任务查询测试",
                                owner_id=users["owner"],
                                status="archived" if i == 2 else "active",
                            )
                        )
                    session.flush()
                    for role in ("owner", "admin", "member", "removed"):
                        session.add(
                            Membership(
                                workspace_id=spaces[0],
                                user_id=users[role],
                                role="member" if role == "removed" else role,
                                status="removed" if role == "removed" else "active",
                            )
                        )
                    for wid in spaces[1:]:
                        session.add(Membership(workspace_id=wid, user_id=users["owner"], role="owner", status="active"))
                    for name in names:
                        wid = (
                            spaces[1]
                            if name in ("other", "mismatched")
                            else spaces[2]
                            if name == "archived"
                            else spaces[0]
                        )
                        session.add(
                            KnowledgeBase(
                                id=bases[name],
                                workspace_id=wid,
                                name=name,
                                visibility="managers" if name == "private" else "workspace",
                            )
                        )
                        session.flush()
                        session.add(
                            Document(
                                id=documents[name],
                                workspace_id=wid,
                                knowledge_base_id=bases[name],
                                filename="test.txt",
                                content_hash="a" * 64,
                                size_bytes=10,
                                deleted_at=datetime.now(UTC) if name == "deleted" else None,
                            )
                        )
                        session.flush()
                        session.add(
                            DocumentVersion(
                                id=versions[name],
                                document_id=documents[name],
                                object_key=f"documents/{uuid4().hex}/source",
                            )
                        )
                        session.flush()
                        # 故意构造跨空间关联，验证读取时不会泄露任务。
                        job = create_parse_job(
                            session,
                            workspace_id=spaces[0] if name == "mismatched" else wid,
                            document_version_id=versions[name],
                        )
                        jobs[name] = job.id
                    check(
                        job.status == "queued" and job.attempt == 0 and job.progress == 0,
                        "创建任务取得编号及数据库默认值",
                    )

                app.dependency_overrides[get_db] = isolated_db
                for role, uid in users.items():
                    tokens[role] = create_session(redis_client, uid, 1, ttl_seconds=300)

                with TestClient(app) as client:

                    def fetch(role="owner", name="shared", wid=None, jid=None, params=None):
                        client.cookies.clear()
                        if role:
                            client.cookies.set(settings.session_cookie_name, tokens[role], path=settings.cookie_path)
                        return client.get(
                            f"/api/v1/workspaces/{wid or spaces[0]}/jobs/{jid or jobs[name]}", params=params
                        )

                    def fetch_version(role="owner", name="shared", wid=None, vid=None):
                        client.cookies.clear()
                        if role:
                            client.cookies.set(settings.session_cookie_name, tokens[role], path=settings.cookie_path)
                        return client.get(
                            f"/api/v1/workspaces/{wid or spaces[0]}/jobs/by-version/{vid or versions[name]}"
                        )

                    check(fetch_version(None).status_code == 401, "按版本查询任务同样要求登录")
                    for role in ("owner", "admin", "member"):
                        response = fetch_version(role)
                        check(
                            response.status_code == 200
                            and response.json()["id"] == str(jobs["shared"])
                            and response.json()["document_version_id"] == str(versions["shared"])
                            and response.headers.get("Cache-Control") == "no-store",
                            f"{role} 按版本取得正确任务，GET 无需 CSRF 且禁止缓存：{response.status_code}",
                        )
                    for role in ("owner", "admin"):
                        check(fetch_version(role, "private").status_code == 200, f"{role} 按版本查询内部任务")
                    for role in ("member", "removed", "outsider"):
                        check(fetch_version(role, "private").status_code == 404, f"{role} 无法按版本读取内部任务")
                    for name in ("other", "deleted", "mismatched"):
                        check(fetch_version(name=name).status_code == 404, f"按版本拒绝 {name} 文档关联")
                    check(fetch_version(name="other", wid=spaces[1]).status_code == 200, "另一空间按版本独立授权")
                    check(fetch_version(wid=spaces[1]).status_code == 404, "替换空间编号不能定位原版本任务")
                    check(
                        fetch_version(name="archived", wid=spaces[2]).status_code == 404,
                        "按版本查询也拒绝已归档空间",
                    )
                    missing_version = fetch_version(vid=uuid4())
                    check(
                        missing_version.status_code == 404
                        and missing_version.json() == {"detail": "任务不存在或不可访问"}
                        and missing_version.headers.get("Cache-Control") == "no-store",
                        "未知版本统一返回不可访问且禁止缓存",
                    )
                    check(fetch_version(vid="invalid").status_code == 422, "非法版本编号被拒绝")

                    check(fetch(None).status_code == 401, "未登录不能查询任务")
                    for role in ("owner", "admin", "member"):
                        response = fetch(role)
                        check(
                            response.status_code == 200,
                            f"{role} 可查询共享任务，GET 无需 CSRF；实际响应：{response.status_code} {response.text}"
                            if response.status_code != 200
                            else f"{role} 可查询共享任务，GET 无需 CSRF",
                        )
                    body = response.json()
                    check(
                        body["id"] == str(jobs["shared"])
                        and body["document_version_id"] == str(versions["shared"])
                        and body["workspace_id"] == str(spaces[0]),
                        "返回任务及所属版本、空间编号正确",
                    )
                    check(
                        body["type"] == "parse_document"
                        and body["status"] == "queued"
                        and body["progress"] == 0
                        and body["attempt"] == 0
                        and body["error_code"] is None,
                        "初始任务状态正确",
                    )
                    check(response.headers.get("Cache-Control") == "no-store", "任务进度禁止缓存")
                    expected_fields = {
                        "id",
                        "workspace_id",
                        "document_version_id",
                        "type",
                        "status",
                        "attempt",
                        "progress",
                        "error_code",
                        "created_at",
                        "updated_at",
                    }
                    check(set(body) == expected_fields, "响应仅包含声明字段，不暴露存储路径和心跳")
                    for role in ("owner", "admin"):
                        check(fetch(role, name="private").status_code == 200, f"{role} 可查询内部知识库任务")
                    hidden = fetch("member", name="private")
                    missing = fetch("member", jid=uuid4())
                    check(
                        hidden.status_code == missing.status_code == 404
                        and hidden.json() == missing.json() == {"detail": "任务不存在或不可访问"},
                        "内部任务与不存在任务返回相同的 404",
                    )
                    check(hidden.headers.get("Cache-Control") == "no-store", "任务拒绝响应禁止缓存")
                    check(
                        fetch("member", name="private", params={"user_id": str(users["owner"])}).status_code == 404,
                        "查询参数不能伪造登录身份",
                    )
                    for role in ("removed", "outsider"):
                        check(fetch(role).status_code == 404, f"{role} 不能查询任务")
                    check(fetch(name="other").status_code == 404, "不能在当前空间读取另一空间任务")
                    check(fetch(name="other", wid=spaces[1]).status_code == 200, "有权限的另一空间可独立查询")
                    check(fetch(wid=spaces[1]).status_code == 404, "仅替换空间编号不能读取原空间任务")
                    for name in ("deleted", "mismatched"):
                        check(fetch(name=name).status_code == 404, f"{name} 文档关联拒绝查询")
                    check(fetch(name="archived", wid=spaces[2]).status_code == 404, "所有者也不能查询已归档空间任务")
                    check(fetch(wid=uuid4()).status_code == 404, "不存在的空间拒绝查询")
                    check(
                        fetch(jid="invalid").status_code == 422 and fetch(wid="invalid").status_code == 422,
                        "非法任务或空间编号被拒绝",
                    )
                    for state, progress, error in (
                        ("running", 25, None),
                        ("failed", 25, "parse_failed"),
                        ("succeeded", 100, None),
                    ):
                        with db() as session, session.begin():
                            job = session.get(Job, jobs["shared"])
                            job.status, job.progress, job.error_code, job.attempt = state, progress, error, 1
                        response = fetch()
                        check(
                            response.status_code == 200
                            and response.json()["status"] == state
                            and response.json()["progress"] == progress
                            and response.json()["error_code"] == error
                            and response.json()["attempt"] == 1,
                            f"查询反映最新 {state} 状态",
                        )
                    with db() as session:
                        check(
                            session.get(DocumentVersion, versions["shared"]).status == "uploaded",
                            "任务成功不会自动将文档标记为已发布",
                        )
                    with db() as session, session.begin():
                        session.get(Membership, (spaces[0], users["admin"])).role = "member"
                    check(fetch("admin", name="private").status_code == 404, "管理员降级后原会话失去内部任务访问权")
                    with db() as session, session.begin():
                        session.get(Membership, (spaces[0], users["admin"])).status = "removed"
                    check(fetch("admin").status_code == 404, "成员移除后原会话立即失去任务访问权")
            finally:
                outer.rollback()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous)
        for token in tokens.values():
            delete_session(redis_client, token)

    with Session(engine) as session:
        for model, column, values in (
            (Job, Job.id, list(jobs.values())),
            (DocumentVersion, DocumentVersion.id, list(versions.values())),
            (Document, Document.id, list(documents.values())),
            (KnowledgeBase, KnowledgeBase.id, list(bases.values())),
            (Membership, Membership.workspace_id, spaces),
            (Workspace, Workspace.id, spaces),
            (User, User.id, list(users.values())),
        ):
            check(
                session.scalar(select(func.count()).select_from(model).where(column.in_(values))) == 0,
                f"{model.__tablename__} 测试记录已回滚",
            )
    check(all(get_session(redis_client, token) is None for token in tokens.values()), "Redis 测试会话已清理")
    print(f"任务查询 API 验证通过：{checked} 项")


if __name__ == "__main__":
    main()
