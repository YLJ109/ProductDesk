"""重试数据库验证：真实 PostgreSQL，队列发送模拟，所有记录最终回滚。"""

from unittest.mock import patch
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.knowledge.exceptions import JobNotFoundError, JobRetryConflictError
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.services import job as service
from app.modules.knowledge.services.processing import complete_parse_job, refresh_parse_job_heartbeat, start_parse_job
from app.modules.workspaces.exceptions import WorkspacePermissionError
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    checked = 0
    users = {role: uuid4() for role in ("owner", "admin", "member")}
    workspace_id, base_id = uuid4(), uuid4()
    names = ("normal", "admin", "conflict", "artifact", "active", "running", "dispatch")
    documents = {name: uuid4() for name in names}
    versions = {name: uuid4() for name in names}
    jobs = {name: uuid4() for name in names}

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with engine.connect() as connection:
        outer = connection.begin()

        def db():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        def retry(name, role="owner"):
            with db() as session:
                return service.retry_parse_job(
                    session, workspace_id=workspace_id, job_id=jobs[name], user_id=users[role]
                )

        def state(name):
            with db() as session:
                job = session.get(Job, jobs[name])
                version = session.get(DocumentVersion, versions[name])
                return job.status, job.attempt, job.progress, job.error_code, job.heartbeat_at, version.status

        try:
            with db() as session, session.begin():
                session.add_all(
                    [User(id=uid, email=f"retry-{uid.hex}@example.com", status="active") for uid in users.values()]
                )
                session.flush()
                session.add(Workspace(id=workspace_id, name="重试测试", owner_id=users["owner"], status="active"))
                session.flush()
                session.add_all(
                    [
                        Membership(workspace_id=workspace_id, user_id=uid, role=role, status="active")
                        for role, uid in users.items()
                    ]
                )
                session.add(KnowledgeBase(id=base_id, workspace_id=workspace_id, name="资料", visibility="managers"))
                session.flush()
                session.add_all(
                    [
                        Document(
                            id=did,
                            workspace_id=workspace_id,
                            knowledge_base_id=base_id,
                            filename=f"{name}.pdf",
                            content_hash="a" * 64,
                            size_bytes=1,
                        )
                        for name, did in documents.items()
                    ]
                )
                session.flush()
                for name in names:
                    session.add(
                        DocumentVersion(
                            id=versions[name],
                            document_id=documents[name],
                            object_key=f"documents/{uuid4().hex}/source",
                            status="uploaded" if name == "conflict" else "failed",
                            parsed_object_key=f"parsed/{versions[name].hex}/{uuid4().hex}.json"
                            if name == "artifact"
                            else None,
                        )
                    )
                session.flush()
                session.get(Document, documents["active"]).active_version_id = versions["active"]
                for name in names:
                    session.add(
                        Job(
                            id=jobs[name],
                            workspace_id=workspace_id,
                            document_version_id=versions[name],
                            type="parse_document",
                            status="running" if name == "running" else "failed",
                            attempt=2,
                            progress=30,
                            error_code="parse_timeout",
                        )
                    )

            with patch.object(service, "enqueue_parse_job") as send:
                try:
                    retry("normal", role="member")
                except WorkspacePermissionError:
                    check(True, "普通成员不能重试")
                else:
                    raise AssertionError("普通成员应拒绝")
                send.assert_not_called()
                result = retry("normal")
                check(result.status == "queued" and result.attempt == 2, "所有者重试成功，领取前不增加轮次")
                check(state("normal") == ("queued", 2, 0, None, None, "uploaded"), "任务与版本一起重置")
                check(send.call_count == 1, "重试成功发送一次队列消息")
                try:
                    retry("normal")
                except JobRetryConflictError:
                    check(send.call_count == 1, "重复请求被拒绝且不重复发送")
                else:
                    raise AssertionError("排队任务不能重复重试")
                check(retry("admin", role="admin").status == "queued", "管理员可以重试内部知识库任务")

                for name in ("conflict", "artifact", "active", "running"):
                    before, sent = state(name), send.call_count
                    try:
                        retry(name)
                    except JobRetryConflictError:
                        check(state(name) == before and send.call_count == sent, f"{name} 冲突回滚且不发送")
                    else:
                        raise AssertionError(f"{name} 应拒绝重试")

                with db() as session:
                    check(
                        start_parse_job(session, workspace_id=workspace_id, job_id=jobs["normal"]) == 3,
                        "重新领取后轮次递增为 3",
                    )
                with db() as session:
                    check(
                        not refresh_parse_job_heartbeat(
                            session, workspace_id=workspace_id, job_id=jobs["normal"], attempt=2
                        ),
                        "旧轮次不能更新新轮次心跳",
                    )
                with db() as session:
                    check(
                        not complete_parse_job(
                            session,
                            workspace_id=workspace_id,
                            job_id=jobs["normal"],
                            attempt=2,
                            object_key=f"parsed/{versions['normal'].hex}/{uuid4().hex}.json",
                            parser_version="test-v1",
                        ),
                        "旧轮次不能提交新轮次结果",
                    )
                with db() as session:
                    check(
                        complete_parse_job(
                            session,
                            workspace_id=workspace_id,
                            job_id=jobs["normal"],
                            attempt=3,
                            object_key=f"parsed/{versions['normal'].hex}/{uuid4().hex}.json",
                            parser_version="test-v1",
                        ),
                        "新轮次可以正常完成",
                    )

            with patch.object(service, "enqueue_parse_job", side_effect=RuntimeError("模拟队列不可用")):
                check(retry("dispatch").status == "queued", "队列发送失败仍保留已提交排队状态")
            with db() as session:
                try:
                    service.retry_parse_job(session, workspace_id=workspace_id, job_id=uuid4(), user_id=users["owner"])
                except JobNotFoundError:
                    check(True, "不存在任务被拒绝")
                else:
                    raise AssertionError("不存在任务应拒绝")
        finally:
            outer.rollback()

        with db() as session:
            check(
                session.get(User, users["owner"]) is None and session.get(Job, jobs["normal"]) is None,
                "测试数据全部回滚",
            )
    print(f"解析重试数据库验证通过：{checked} 项，不调用 Redis 或 MinerU")


if __name__ == "__main__":
    main()
