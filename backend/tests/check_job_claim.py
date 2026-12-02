"""任务领取验证：真实 PostgreSQL、随机测试记录，最终按编号清理；不启动 Worker。"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.db.session import engine
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.repositories.job import (
    claim_parse_job,
    fail_parse_job,
    heartbeat_parse_job,
    list_queued_parse_jobs,
    reserve_parse_job_dispatch,
    succeed_parse_job,
)
from app.modules.products.models.product import Product  # noqa: F401  # 注册文档外键目标
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    checked = 0
    uid, wid, bid, did = (uuid4() for _ in range(4))
    names = ("normal", "rollback", "race", "failed", "succeeded", "wrong_type")
    versions = {name: uuid4() for name in names}
    jobs = {name: uuid4() for name in names}

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    def claim(name, workspace_id=wid):
        with Session(engine, expire_on_commit=False) as session, session.begin():
            return claim_parse_job(session, workspace_id=workspace_id, job_id=jobs[name])

    try:
        with Session(engine) as session, session.begin():
            session.add(User(id=uid, email=f"claim-{uid.hex}@example.com", status="active"))
            session.flush()
            session.add(Workspace(id=wid, name="任务领取测试", owner_id=uid, status="active"))
            session.flush()
            session.add(KnowledgeBase(id=bid, workspace_id=wid, name="测试资料", visibility="managers"))
            session.flush()
            session.add(
                Document(
                    id=did,
                    workspace_id=wid,
                    knowledge_base_id=bid,
                    filename="test.txt",
                    content_hash="a" * 64,
                    size_bytes=1,
                )
            )
            session.flush()
            for name in names:
                session.add(
                    DocumentVersion(id=versions[name], document_id=did, object_key=f"documents/{uuid4().hex}/source")
                )
            session.flush()
            for name in names:
                state = name if name in ("failed", "succeeded") else "queued"
                session.add(
                    Job(
                        id=jobs[name],
                        workspace_id=wid,
                        document_version_id=versions[name],
                        type="other" if name == "wrong_type" else "parse_document",
                        status=state,
                    )
                )

        cutoff = datetime.now(UTC) - timedelta(seconds=300)
        with Session(engine) as session, session.begin():
            row = session.get(Job, jobs["normal"])
            row.updated_at = cutoff - timedelta(seconds=1)
        with Session(engine) as session, session.begin():
            candidates = list_queued_parse_jobs(session, cutoff=cutoff)
            check(jobs["normal"] in {job.id for job in candidates}, "旧排队任务可被补投扫描找到")
            check(
                reserve_parse_job_dispatch(session, workspace_id=wid, job_id=jobs["normal"], cutoff=cutoff),
                "首次补投预留成功",
            )
            check(
                not reserve_parse_job_dispatch(session, workspace_id=wid, job_id=jobs["normal"], cutoff=cutoff),
                "同一窗口不能重复预留补投",
            )
        with Session(engine) as session:
            candidates = list_queued_parse_jobs(session, cutoff=cutoff)
            check(jobs["normal"] not in {job.id for job in candidates}, "补投后等待新的时间窗口，避免挤占后续任务")

        check(claim("normal", uuid4()) is None, "错误空间不能领取任务")
        with Session(engine) as session, session.begin():
            check(claim_parse_job(session, workspace_id=wid, job_id=uuid4()) is None, "不存在的任务不能领取")
        job = claim("normal")
        check(job is not None and job.status == "running" and job.attempt == 1, "首次领取成功，状态及执行次数更新")
        check(
            job.progress == 0 and job.error_code is None and job.heartbeat_at is not None,
            "领取时初始化进度、错误和心跳",
        )
        check(claim("normal") is None, "执行中的任务不能重复领取")
        for name in ("failed", "succeeded", "wrong_type"):
            check(claim(name) is None, f"{name} 任务不能直接领取")

        with Session(engine) as session:
            job = claim_parse_job(session, workspace_id=wid, job_id=jobs["rollback"])
            check(job is not None, "回滚前可领取排队任务")
            session.rollback()
        with Session(engine) as session:
            job = session.get(Job, jobs["rollback"])
            check(
                job.status == "queued" and job.attempt == 0 and job.heartbeat_at is None, "回滚后状态、次数和心跳恢复"
            )
        check(claim("rollback") is not None, "回滚后的任务可以重新领取")

        def update_job(action, name="normal", attempt=1, workspace_id=wid, **kwargs):
            with Session(engine) as session, session.begin():
                return action(session, workspace_id=workspace_id, job_id=jobs[name], attempt=attempt, **kwargs)

        check(update_job(heartbeat_parse_job, progress=60), "当前执行者可以更新心跳和进度")
        check(update_job(heartbeat_parse_job, progress=30), "较小进度仍允许更新心跳")
        with Session(engine) as session:
            check(session.get(Job, jobs["normal"]).progress == 60, "进度不会从 60 倒退到 30")
        for value in (-1, 100, 101):
            try:
                update_job(heartbeat_parse_job, progress=value)
            except ValueError:
                check(True, f"执行中拒绝非法进度 {value}")
            else:
                raise AssertionError(f"非法进度 {value} 未被拒绝")
        for action, kwargs in (
            (heartbeat_parse_job, {"progress": 80}),
            (succeed_parse_job, {}),
            (fail_parse_job, {"error_code": "parse_failed"}),
        ):
            check(not update_job(action, workspace_id=uuid4(), **kwargs), "错误空间不能更新任务状态")
            check(not update_job(action, attempt=0, **kwargs), "错误执行轮次不能更新任务状态")
        with Session(engine) as session:
            check(session.get(Job, jobs["normal"]).progress == 60, "被拒绝的状态更新未改变进度")
        with Session(engine) as session:
            check(succeed_parse_job(session, workspace_id=wid, job_id=jobs["normal"], attempt=1), "事务内可以标记成功")
            session.rollback()
        with Session(engine) as session:
            check(session.get(Job, jobs["normal"]).status == "running", "成功更新回滚后仍为执行中")
        check(update_job(succeed_parse_job), "当前执行者可以完成任务")
        with Session(engine) as session:
            job = session.get(Job, jobs["normal"])
            check(
                job.status == "succeeded" and job.progress == 100 and job.error_code is None,
                "成功状态、进度和错误字段正确",
            )
        for action, kwargs in (
            (heartbeat_parse_job, {"progress": 80}),
            (succeed_parse_job, {}),
            (fail_parse_job, {"error_code": "parse_failed"}),
        ):
            check(not update_job(action, **kwargs), "已成功任务拒绝后续心跳和结果覆盖")

        # 仅测试夹具模拟第二轮已领取；生产重试流程尚未实现。
        with Session(engine) as session, session.begin():
            job = session.get(Job, jobs["rollback"])
            job.attempt = 2
            job.progress = 45
        for action, kwargs in (
            (heartbeat_parse_job, {"progress": 90}),
            (succeed_parse_job, {}),
            (fail_parse_job, {"error_code": "old_failure"}),
        ):
            check(not update_job(action, name="rollback", attempt=1, **kwargs), "第一轮执行者不能覆盖第二轮任务")
        for value in ("", "x" * 101):
            try:
                update_job(fail_parse_job, name="rollback", attempt=2, error_code=value)
            except ValueError:
                check(True, "拒绝空或过长错误标识")
            else:
                raise AssertionError("非法错误标识未被拒绝")
        check(update_job(fail_parse_job, name="rollback", attempt=2, error_code="parse_failed"), "当前轮次可以记录失败")
        with Session(engine) as session:
            job = session.get(Job, jobs["rollback"])
            check(
                job.status == "failed" and job.progress == 45 and job.error_code == "parse_failed",
                "失败保留原进度和错误标识",
            )
        for action, kwargs in (
            (heartbeat_parse_job, {"progress": 90}),
            (succeed_parse_job, {}),
            (fail_parse_job, {"error_code": "overwrite"}),
        ):
            check(not update_job(action, name="rollback", attempt=2, **kwargs), "已失败任务拒绝后续状态覆盖")

        barrier = Barrier(2, timeout=10)

        def worker():
            with Session(engine) as session, session.begin():
                session.execute(text("SET LOCAL statement_timeout = '15000ms'"))
                session.execute(text("SET LOCAL lock_timeout = '10000ms'"))
                pid = session.scalar(text("SELECT pg_backend_pid()"))
                barrier.wait()  # 两个连接就绪后再同时尝试更新
                result = claim_parse_job(session, workspace_id=wid, job_id=jobs["race"])
                return result is not None, pid

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(worker) for _ in range(2)]
            results = [future.result(timeout=25) for future in futures]
        check(len({pid for _, pid in results}) == 2, "并发使用两个独立 PostgreSQL 连接")
        check(sum(won for won, _ in results) == 1, "同一任务并发领取只有一次成功")
        with Session(engine) as session:
            job = session.get(Job, jobs["race"])
            check(job.status == "running" and job.attempt == 1, "竞争结束后执行次数仅增加一次")
    finally:
        # 精确清理本轮随机编号，不操作已有业务记录。
        with Session(engine) as session, session.begin():
            session.execute(delete(Job).where(Job.id.in_(jobs.values())))
            session.execute(delete(DocumentVersion).where(DocumentVersion.id.in_(versions.values())))
            session.execute(delete(Document).where(Document.id == did))
            session.execute(delete(KnowledgeBase).where(KnowledgeBase.id == bid))
            session.execute(delete(Workspace).where(Workspace.id == wid))
            session.execute(delete(User).where(User.id == uid))

    with Session(engine) as session:
        for model, ids in (
            (Job, list(jobs.values())),
            (DocumentVersion, list(versions.values())),
            (Document, [did]),
            (KnowledgeBase, [bid]),
            (Workspace, [wid]),
            (User, [uid]),
        ):
            count = session.scalar(select(func.count()).select_from(model).where(model.id.in_(ids)))
            check(count == 0, f"{model.__tablename__} 测试记录已清理")
    print(f"任务领取与状态流转验证通过：{checked} 项")


if __name__ == "__main__":
    main()
