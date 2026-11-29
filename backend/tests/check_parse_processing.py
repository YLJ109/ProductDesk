"""解析事务验证：使用 PostgreSQL 保存点，所有测试记录最终回滚，不调用云服务。"""

from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy.orm import Session

from app.db import model_registry  # noqa: F401  # 注册全部模型
from app.db.session import engine
from app.integrations import storage
from app.modules.auth.models.user import User
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.knowledge.repositories import job as job_repository
from app.modules.knowledge.services.processing import (
    complete_parse_job,
    fail_parse_job,
    get_parse_job_input,
    run_parse_job,
    start_parse_job,
)
from app.modules.rag.exceptions import DocumentParseError
from app.modules.rag.schemas import ParsedDocument
from app.modules.workspaces.models.workspace import Workspace


def main() -> None:
    checked = 0
    user_id, workspace_id, base_id, document_id = (uuid4() for _ in range(4))
    names = (
        "normal",
        "start_failure",
        "finish_failure",
        "parse_failure",
        "failure_rollback",
        "pipeline",
        "invalid_text",
        "index_failure",
    )
    versions = {name: uuid4() for name in names}
    jobs = {name: uuid4() for name in names}

    def check(condition, label):
        nonlocal checked
        assert condition, label
        checked += 1
        print(f"PASS {checked}: {label}")

    with engine.connect() as connection:
        transaction = connection.begin()  # 外层事务只用于隔离测试记录

        def session_factory():
            return Session(bind=connection, join_transaction_mode="create_savepoint")

        def start(name, scope=workspace_id):
            with session_factory() as session:
                return start_parse_job(session, workspace_id=scope, job_id=jobs[name])

        def finish(name, attempt=1, scope=workspace_id):
            with session_factory() as session:
                return complete_parse_job(
                    session,
                    workspace_id=scope,
                    job_id=jobs[name],
                    attempt=attempt,
                    object_key=f"parsed/{versions[name].hex}/{uuid4().hex}.json",
                    parser_version="text-v1",
                )

        def fail(name, attempt=1, scope=workspace_id, error_code="text_parse_failed"):
            with session_factory() as session:
                return fail_parse_job(
                    session, workspace_id=scope, job_id=jobs[name], attempt=attempt, error_code=error_code
                )

        def failure_details(name):
            with session_factory() as session:
                job = session.get(Job, jobs[name])
                return job.error_code, job.heartbeat_at

        def state(name):
            with session_factory() as session:
                job = session.get(Job, jobs[name])
                version = session.get(DocumentVersion, versions[name])
                return job.status, job.attempt, job.progress, version.status, version.parsed_object_key

        try:
            with session_factory() as session, session.begin():
                session.add(User(id=user_id, email=f"processing-{user_id.hex}@example.com", status="active"))
                session.flush()
                session.add(Workspace(id=workspace_id, name="解析事务测试", owner_id=user_id, status="active"))
                session.flush()
                session.add(
                    KnowledgeBase(id=base_id, workspace_id=workspace_id, name="测试资料", visibility="managers")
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
                            status="failed" if name == "start_failure" else "uploaded",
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
                        )
                    )

            check(start("normal", uuid4()) is None, "错误空间不能领取")
            check(start("normal") == 1, "领取成功并返回第一次执行轮次")
            check(state("normal") == ("running", 1, 0, "parsing", None), "任务和版本状态同时更新")
            check(start("normal") is None, "重复领取被拒绝")
            with session_factory() as session:
                source = get_parse_job_input(session, workspace_id=workspace_id, job_id=jobs["normal"], attempt=1)
                check(
                    source is not None and source.document_version_id == versions["normal"], "解析输入属于任务关联版本"
                )
                check(not session.in_transaction(), "取得解析输入后事务已结束")
                with session.begin():
                    expected_key = session.get(DocumentVersion, versions["normal"]).object_key
            check(
                source.filename == "test.txt" and source.object_key == expected_key, "会话关闭后仍可读取正确的文件信息"
            )
            try:
                source.filename = "changed.txt"
            except FrozenInstanceError:
                check(True, "解析输入不可直接修改")
            else:
                raise AssertionError("解析输入应为只读")
            for scope, job_id, attempt in (
                (uuid4(), jobs["normal"], 1),
                (workspace_id, uuid4(), 1),
                (workspace_id, jobs["normal"], 0),
            ):
                with session_factory() as session:
                    check(
                        get_parse_job_input(session, workspace_id=scope, job_id=job_id, attempt=attempt) is None,
                        "错误空间、不存在任务或旧轮次不能读取解析输入",
                    )
            check(not finish("normal", attempt=2), "错误轮次不能完成任务")
            check(not finish("normal", scope=uuid4()), "错误空间不能完成任务")
            check(state("normal") == ("running", 1, 0, "parsing", None), "拒绝写入后状态保持不变")
            check(finish("normal"), "当前轮次可以保存解析结果")
            snapshot = state("normal")
            check(snapshot[:3] == ("succeeded", 1, 100) and snapshot[4] is not None, "任务完成和产物关联同时生效")
            check(not finish("normal"), "重复完成被拒绝")
            check(state("normal") == snapshot, "重复完成不会覆盖已有产物")
            with session_factory() as session:
                index_id = job_repository.get_queued_index_job_id(
                    session, workspace_id=workspace_id, parse_job_id=jobs["normal"]
                )
                check(index_id is not None, "解析完成后自动创建排队中的索引任务")
                index_job = session.get(Job, index_id)
                check(
                    index_job.document_version_id == versions["normal"] and index_job.type == "index_document",
                    "索引任务关联正确版本",
                )
                check(
                    job_repository.get_queued_index_job_id(session, workspace_id=uuid4(), parse_job_id=jobs["normal"])
                    is None,
                    "跨空间不能取得待投递索引任务",
                )
                check(
                    job_repository.get_queued_index_job_id(session, workspace_id=workspace_id, parse_job_id=index_id)
                    is None,
                    "索引任务不能充当解析任务查询入口",
                )
                index_job.status = "running"
                session.flush()
                check(
                    job_repository.get_queued_index_job_id(
                        session, workspace_id=workspace_id, parse_job_id=jobs["normal"]
                    )
                    is None,
                    "已运行的索引任务不再投递",
                )

            check(start("index_failure") == 1, "准备索引任务创建失败场景")
            with patch.object(job_repository, "create_index_job", side_effect=RuntimeError("模拟索引任务创建失败")):
                try:
                    finish("index_failure")
                except RuntimeError:
                    check(
                        state("index_failure") == ("running", 1, 0, "parsing", None),
                        "索引创建失败时，解析完成与正文关联一起回滚",
                    )
                else:
                    raise AssertionError("索引创建失败应向外传播")
            with session_factory() as session:
                check(
                    get_parse_job_input(session, workspace_id=workspace_id, job_id=jobs["normal"], attempt=1) is None,
                    "已完成任务不能再次取得解析输入",
                )

            try:
                start("start_failure")
            except RuntimeError:
                check(state("start_failure") == ("queued", 0, 0, "failed", None), "版本启动失败时领取及轮次全部回滚")
            else:
                raise AssertionError("版本启动失败应抛出异常")

            check(start("finish_failure") == 1, "准备结果关联失败场景")
            with session_factory() as session, session.begin():
                session.get(DocumentVersion, versions["finish_failure"]).status = "failed"
            with session_factory() as session:
                try:
                    get_parse_job_input(session, workspace_id=workspace_id, job_id=jobs["finish_failure"], attempt=1)
                except RuntimeError:
                    check(not session.in_transaction(), "版本状态异常时拒绝读取并结束事务")
                else:
                    raise AssertionError("失败版本不能读取解析输入")
            try:
                finish("finish_failure")
            except RuntimeError:
                check(state("finish_failure") == ("running", 1, 0, "failed", None), "关联失败时任务完成状态和进度回滚")
            else:
                raise AssertionError("关联失败应抛出异常")
            check(not fail("normal"), "成功任务不能被迟到的失败通知覆盖")
            check(state("normal") == snapshot, "迟到通知不修改已保存产物")
            check(start("parse_failure") == 1, "准备解析失败场景")
            with session_factory() as session, session.begin():
                session.get(Job, jobs["parse_failure"]).attempt = 2  # 模拟后续轮次已经取得执行权
                session.get(Job, jobs["parse_failure"]).progress = 35
            before = state("parse_failure"), failure_details("parse_failure")
            check(not fail("parse_failure", attempt=1), "旧轮次不能报告失败")
            check(not fail("parse_failure", attempt=2, scope=uuid4()), "错误空间不能报告失败")
            check(
                (state("parse_failure"), failure_details("parse_failure")) == before,
                "被拒绝的通知不修改状态、错误和心跳",
            )
            for invalid_code in ("", "x" * 101):
                try:
                    fail("parse_failure", attempt=2, error_code=invalid_code)
                except ValueError:
                    check(
                        (state("parse_failure"), failure_details("parse_failure")) == before, "非法错误标识不修改任务"
                    )
                else:
                    raise AssertionError("非法错误标识应被拒绝")
            check(fail("parse_failure", attempt=2), "当前轮次可以报告解析失败")
            check(state("parse_failure") == ("failed", 2, 35, "failed", None), "任务和版本同步失败并保留已有进度")
            check(failure_details("parse_failure")[0] == "text_parse_failed", "保存简短错误标识")
            failed_snapshot = state("parse_failure"), failure_details("parse_failure")
            check(not fail("parse_failure", attempt=2, error_code="other_error"), "重复失败通知被拒绝")
            check(
                (state("parse_failure"), failure_details("parse_failure")) == failed_snapshot,
                "重复失败不覆盖错误和心跳",
            )

            check(start("failure_rollback") == 1, "准备失败状态回滚场景")
            with session_factory() as session, session.begin():
                session.get(DocumentVersion, versions["failure_rollback"]).parsed_object_key = "parsed/existing.json"
            before = state("failure_rollback"), failure_details("failure_rollback")
            try:
                fail("failure_rollback")
            except RuntimeError:
                check(
                    (state("failure_rollback"), failure_details("failure_rollback")) == before,
                    "版本拒绝失败更新时任务状态、错误和心跳全部回滚",
                )
            else:
                raise AssertionError("已有产物的版本不能标记解析失败")
            with TemporaryDirectory(prefix="productdesk-pipeline-") as temp:
                root = Path(temp)
                settings = SimpleNamespace(storage_root=root, max_upload_bytes=1024, max_parsed_bytes=2048)
                content = "# 产品说明\n安装步骤：连接电源。".encode("utf-8")
                with session_factory() as session:
                    source_keys = {
                        name: session.get(DocumentVersion, versions[name]).object_key
                        for name in ("pipeline", "invalid_text")
                    }
                for name, source_key in source_keys.items():
                    source_path = root / source_key
                    source_path.parent.mkdir(parents=True)
                    source_path.write_bytes(content if name == "pipeline" else b"\xff")
                with patch.object(storage, "get_settings", return_value=settings):
                    with session_factory() as session:
                        check(
                            run_parse_job(session, workspace_id=workspace_id, job_id=jobs["pipeline"]),
                            "真实文本解析流程执行成功",
                        )
                        check(not session.in_transaction(), "完整解析结束后数据库事务已关闭")
                    with session_factory() as session:
                        version = session.get(DocumentVersion, versions["pipeline"])
                        artifact = root / version.parsed_object_key
                        parsed = ParsedDocument.model_validate_json(artifact.read_bytes())
                        check(
                            parsed.blocks[0].text == content.decode("utf-8") and version.parser_version == "text-v1",
                            "数据库关联的真实产物包含原文和正确解析器版本",
                        )
                        job = session.get(Job, jobs["pipeline"])
                        check(
                            job.status == "succeeded" and job.progress == 100 and job.attempt == 1,
                            "真实解析完成后任务状态、进度和轮次正确",
                        )
                        check(session.get(Document, document_id).active_version_id is None, "解析成功不会自动发布文档")
                    before_files = {path.relative_to(root) for path in root.rglob("*") if path.is_file()}
                    with session_factory() as session:
                        check(
                            not run_parse_job(session, workspace_id=workspace_id, job_id=jobs["pipeline"]),
                            "重复执行已完成任务直接跳过",
                        )
                    check(
                        before_files == {path.relative_to(root) for path in root.rglob("*") if path.is_file()},
                        "重复执行不新增或删除文件",
                    )
                    with session_factory() as session:
                        try:
                            run_parse_job(session, workspace_id=workspace_id, job_id=jobs["invalid_text"])
                        except DocumentParseError:
                            check(not session.in_transaction(), "真实解析异常向外传播且事务关闭")
                        else:
                            raise AssertionError("无效 UTF-8 应解析失败")
                    check(
                        state("invalid_text") == ("failed", 1, 0, "failed", None),
                        "真实解析失败同步更新任务与版本且不关联产物",
                    )
                    check(failure_details("invalid_text")[0] == "document_parse_failed", "真实解析失败保存简短错误标识")
                    check(len(list(root.glob("parsed/*/*.json"))) == 1, "失败解析不产生额外结果文件")
            check(not root.exists(), "解析闭环临时文件已清理")
        finally:
            transaction.rollback()  # 即使断言失败，也不保留测试数据

        with Session(bind=connection) as session:
            check(session.get(User, user_id) is None and session.get(Job, jobs["normal"]) is None, "测试记录已回滚")

    print(f"解析事务验证通过：{checked} 项")


if __name__ == "__main__":
    main()
