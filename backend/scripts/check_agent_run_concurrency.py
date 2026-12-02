"""真实 PostgreSQL 并发检查；仅清理本次创建的专属测试记录。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

from sqlalchemy import delete, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db import model_registry  # noqa: F401
from app.db.session import engine
from app.modules.agent import run_service
from app.modules.agent.exceptions import AgentRunConflictError
from app.modules.agent.models import AgentRun
from app.modules.agent.schemas import AgentRunCreate
from app.modules.auth.models.user import User
from app.modules.conversations.exceptions import ConversationNotFoundError
from app.modules.conversations.models.conversation import Conversation
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def race(operation):
    """两个独立连接同时发起业务操作，数据库设置有限等待。"""
    barrier = Barrier(2, timeout=10)

    def invoke(index):
        with engine.connect() as connection:
            connection.execute(text("SET statement_timeout = '15s'"))
            connection.execute(text("SET lock_timeout = '8s'"))
            connection.commit()
            with Session(connection, expire_on_commit=False) as session:
                barrier.wait()
                try:
                    return operation(session, index)
                except AgentRunConflictError:
                    return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(invoke, index) for index in range(2)]
        return [future.result(timeout=25) for future in futures]


def check_unique(scope, *, request_id, expected):
    """绕过 Service，确认已迁移数据库的唯一约束仍然有效。"""
    try:
        with Session(engine) as session, session.begin():
            session.add(
                AgentRun(
                    workspace_id=scope["workspace_id"],
                    knowledge_base_id=scope["knowledge_base_id"],
                    created_by=scope["user_id"],
                    conversation_id=scope["conversation_id"],
                    request_id=request_id,
                )
            )
            session.flush()
            raise AssertionError(f"数据库没有拒绝重复记录：{expected}")
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        assert constraint == expected, f"触发了其他约束：{constraint}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="创建并清理专属测试数据，运行真实数据库检查")
    if not parser.parse_args().run:
        print("加 --run 执行；需要 PostgreSQL，不需要 API、Worker、Milvus 或模型。")
        return
    if engine.dialect.name != "postgresql":
        raise SystemExit("本脚本只验收 PostgreSQL。")
    uid, other_uid, wid, kid, cid = (uuid4() for _ in range(5))
    scope = dict(workspace_id=wid, knowledge_base_id=kid, user_id=uid, conversation_id=cid)
    print(f"测试空间：{wid}；测试会话：{cid}")
    try:
        with Session(engine) as session, session.begin():
            session.add_all([User(id=value, email=f"p7-{value.hex}@example.invalid") for value in (uid, other_uid)])
            session.flush()
            session.add(Workspace(id=wid, name=f"P7并发验收-{wid.hex[:8]}", owner_id=uid))
            session.flush()
            session.add_all(
                [
                    Membership(workspace_id=wid, user_id=value, role="owner" if value == uid else "member")
                    for value in (uid, other_uid)
                ]
            )
            session.add(KnowledgeBase(id=kid, workspace_id=wid, name="P7专属测试", visibility="workspace"))
            session.flush()
            session.add(Conversation(id=cid, workspace_id=wid, knowledge_base_id=kid, created_by=uid, mode="agent"))

        request_id = uuid4()
        results = race(
            lambda session, _: run_service.create_run(session, AgentRunCreate(request_id=request_id), **scope)
        )
        assert all(results) and results[0].id == results[1].id, "同请求并发创建未返回同一记录"
        first_id = results[0].id
        check_unique(scope, request_id=uuid4(), expected="uq_agent_runs_active_conversation")
        print("通过 1/5：同请求并发去重，数据库拒绝第二个活跃执行")

        results = race(lambda session, _: run_service.claim_run(session, run_id=first_id, **scope))
        assert sum(result is not None for result in results) == 1, "同执行被重复领取"
        with Session(engine) as session:
            run_service.finish_run(session, run_id=first_id, status="completed", **scope)
        check_unique(scope, request_id=request_id, expected="uq_agent_runs_request")
        print("通过 2/5：并发领取只有一次成功，已结束请求仍受唯一约束保护")

        request_ids = [uuid4(), uuid4()]
        results = race(
            lambda session, index: run_service.create_run(
                session, AgentRunCreate(request_id=request_ids[index]), **scope
            )
        )
        winners = [result for result in results if result is not None]
        assert len(winners) == 1, "不同请求同时创建了多个活跃执行"
        second_id = winners[0].id
        print("通过 3/5：不同请求并发时只创建一个活跃执行，终态释放会话")

        with Session(engine) as session:
            try:
                run_service.get_run(session, run_id=second_id, **dict(scope, user_id=other_uid))
            except ConversationNotFoundError:
                pass
            else:
                raise AssertionError("同空间其他成员读取了不属于自己的执行")
        print("通过 4/5：同空间成员身份不能代替会话所有权")

        with Session(engine) as session:
            run_service.claim_run(session, run_id=second_id, **scope)
        with Session(engine) as session:
            run_service.finish_run(session, run_id=second_id, status="failed", **scope)
        with Session(engine) as session:
            repeated = run_service.finish_run(session, run_id=second_id, status="failed", **scope)
            assert repeated.error_code == "execution_failed"
        with Session(engine) as session:
            rows = session.scalars(select(AgentRun).where(AgentRun.conversation_id == cid)).all()
            assert len(rows) == 2 and {row.status for row in rows} == {"completed", "failed"}
        print("通过 5/5：完成、失败和重复收尾均已提交，数据库状态正确")

        deadline_request = AgentRunCreate(request_id=uuid4())
        before = datetime.now(UTC)
        with Session(engine) as session:
            bounded = run_service.create_run(session, deadline_request, **scope)
        after = datetime.now(UTC)
        duration = timedelta(seconds=get_settings().agent_run_timeout_seconds)
        assert before + duration <= bounded.expires_at <= after + duration
        with Session(engine) as session:
            repeated = run_service.create_run(session, deadline_request, **scope)
        assert repeated.id == bounded.id and repeated.expires_at == bounded.expires_at
        print("期限 1/4：真实新记录有配置期限，重试不延长截止时间")

        with Session(engine) as session, session.begin():
            session.get(AgentRun, bounded.id).expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with Session(engine) as session:
            try:
                run_service.claim_run(session, run_id=bounded.id, **scope)
            except AgentRunConflictError:
                pass
            else:
                raise AssertionError("过期 pending 执行仍被领取")
        with Session(engine) as session:
            replacement = run_service.create_run(session, AgentRunCreate(request_id=uuid4()), **scope)
        with Session(engine) as session:
            old = session.get(AgentRun, bounded.id)
            assert old.status == "expired" and old.error_code == "execution_expired"
        print("期限 2/4：过期执行不能领取，新请求收尾旧执行并释放唯一活动名额")

        with Session(engine) as session:
            run_service.claim_run(session, run_id=replacement.id, **scope)
        with Session(engine) as session, session.begin():
            session.get(AgentRun, replacement.id).expires_at = datetime.now(UTC) - timedelta(seconds=1)
        with Session(engine) as session:
            try:
                run_service.finish_run(session, run_id=replacement.id, status="completed", **scope)
            except AgentRunConflictError:
                pass
            else:
                raise AssertionError("运行超时后接受了迟到结果")
        with Session(engine) as session:
            assert session.get(AgentRun, replacement.id).status == "running"
        print("期限 3/4：迟到完成被拒绝，事务未写入 completed")

        with Session(engine) as session:
            final = run_service.create_run(session, AgentRunCreate(request_id=uuid4()), **scope)
        with Session(engine) as session:
            old_retry = run_service.create_run(session, deadline_request, **scope)
        assert old_retry.id == bounded.id and old_retry.status == "expired"
        with Session(engine) as session:
            rows = session.scalars(select(AgentRun).where(AgentRun.conversation_id == cid)).all()
            active = [row for row in rows if row.status in ("pending", "running", "waiting")]
            assert len(active) == 1 and active[0].id == final.id
            assert session.get(AgentRun, replacement.id).status == "expired"
        print("期限 4/4：旧请求不能复活过期执行，运行超时后仍只有一条新活动执行")

    finally:
        # 只按本次预先生成的 UUID 清理，不按名称匹配已有业务数据。
        with Session(engine) as session, session.begin():
            session.execute(delete(AgentRun).where(AgentRun.conversation_id == cid))
            session.execute(delete(Conversation).where(Conversation.id == cid))
            session.execute(delete(KnowledgeBase).where(KnowledgeBase.id == kid))
            session.execute(delete(Membership).where(Membership.workspace_id == wid))
            session.execute(delete(Workspace).where(Workspace.id == wid))
            session.execute(delete(User).where(User.id.in_((uid, other_uid))))
        print("本次专属数据库测试记录已清理；未调用模型或队列。")


if __name__ == "__main__":
    main()
