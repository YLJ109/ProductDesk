"""超时收尾数据库验证：真实 PostgreSQL 保存点，记录最终回滚，不调用队列或云服务。"""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401
from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.repositories import job as repository
from app.modules.knowledge.services.processing import complete_parse_job, expire_parse_job, refresh_parse_job_heartbeat
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    checked = 0
    user_id, workspace_id, base_id, document_id = (uuid4() for _ in range(4))
    names = ("expired", "recovered", "old_attempt", "rollback", "no_heartbeat", "completed")
    jobs = {name: uuid4() for name in names}
    versions = {name: uuid4() for name in names}
    now = datetime.now(UTC)
    old = now - timedelta(hours=2)
    cutoff = now - timedelta(minutes=30)

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with engine.connect() as connection:
        outer = connection.begin()

        def db():
            return Session(connection, join_transaction_mode="create_savepoint", expire_on_commit=False)

        def expire(name, attempt=2, scope=workspace_id):
            with db() as session:
                return expire_parse_job(session, workspace_id=scope, job_id=jobs[name], attempt=attempt, cutoff=cutoff)

        def state(name):
            with db() as session:
                job = session.get(Job, jobs[name])
                version = session.get(DocumentVersion, versions[name])
                return job.status, job.progress, job.error_code, version.status

        try:
            with db() as session, session.begin():
                session.add(User(id=user_id, email=f"expiry-{user_id.hex}@example.com", status="active"))
                session.flush()
                session.add(Workspace(id=workspace_id, name="超时恢复测试", owner_id=user_id, status="active"))
                session.flush()
                session.add(
                    KnowledgeBase(id=base_id, workspace_id=workspace_id, name="测试资料", visibility="workspace")
                )
                session.flush()
                session.add(
                    Document(
                        id=document_id,
                        workspace_id=workspace_id,
                        knowledge_base_id=base_id,
                        filename="test.txt",
                        content_hash="a" * 64,
                        size_bytes=1,
                    )
                )
                session.flush()
                for name in names:
                    session.add(
                        DocumentVersion(
                            id=versions[name],
                            document_id=document_id,
                            object_key=f"documents/{uuid4().hex}/source",
                            status="uploaded" if name == "rollback" else "parsing",
                        )
                    )
                session.flush()
                for name in names:
                    session.add(
                        Job(
                            id=jobs[name],
                            workspace_id=workspace_id,
                            document_version_id=versions[name],
                            type="parse_document",
                            status="running",
                            attempt=2,
                            progress=30,
                            heartbeat_at=None if name == "no_heartbeat" else old,
                            updated_at=old,
                        )
                    )

            with db() as session:
                candidates = repository.list_stale_parse_jobs(session, cutoff=cutoff, limit=500)
                ids = {job.id for job in candidates}
            check(jobs["expired"] in ids, "旧心跳任务被扫描到")
            check(jobs["no_heartbeat"] in ids, "无心跳时使用 updated_at 判定")
            check(jobs["rollback"] not in ids, "版本不在解析阶段时不进入候选")

            with db() as session:
                check(
                    refresh_parse_job_heartbeat(
                        session, workspace_id=workspace_id, job_id=jobs["recovered"], attempt=2
                    ),
                    "扫描后恢复心跳成功",
                )
            check(not expire("recovered"), "扫描后恢复的任务不能被误标失败")
            check(state("recovered") == ("running", 30, None, "parsing"), "恢复心跳不改变执行状态和进度")
            check(not expire("old_attempt", attempt=1), "旧执行轮次不能收尾当前任务")
            check(not expire("expired", scope=uuid4()), "错误空间不能收尾任务")
            check(expire("expired"), "超时任务可以收尾")
            check(state("expired") == ("failed", 30, "parse_timeout", "failed"), "任务与版本同时失败并保留进度")
            check(not expire("expired"), "重复收尾无副作用")
            with db() as session:
                check(
                    not refresh_parse_job_heartbeat(
                        session, workspace_id=workspace_id, job_id=jobs["expired"], attempt=2
                    ),
                    "超时后迟到心跳被拒绝",
                )
            with db() as session:
                check(
                    not complete_parse_job(
                        session,
                        workspace_id=workspace_id,
                        job_id=jobs["expired"],
                        attempt=2,
                        object_key=f"parsed/{versions['expired'].hex}/{uuid4().hex}.json",
                        parser_version="test-v1",
                    ),
                    "超时后迟到完成被拒绝",
                )
            check(expire("no_heartbeat"), "缺少心跳的旧任务可正常收尾")
            try:
                expire("rollback")
            except RuntimeError:
                check(state("rollback") == ("running", 30, None, "uploaded"), "版本无法更新时回滚任务失败状态")
            else:
                raise AssertionError("版本状态冲突应使事务回滚")
            with db() as session:
                check(
                    complete_parse_job(
                        session,
                        workspace_id=workspace_id,
                        job_id=jobs["completed"],
                        attempt=2,
                        object_key=f"parsed/{versions['completed'].hex}/{uuid4().hex}.json",
                        parser_version="test-v1",
                    ),
                    "任务先完成成功",
                )
            check(not expire("completed"), "已完成任务不会被迟到扫描改为失败")
        finally:
            outer.rollback()

        with db() as session:
            check(session.get(User, user_id) is None and session.get(Job, jobs["expired"]) is None, "测试记录全部回滚")
    print(f"超时收尾数据库验证通过：{checked} 项（顺序交错验证，不是多连接并发压测）")


if __name__ == "__main__":
    main()
