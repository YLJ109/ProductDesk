"""一次性平台浏览器验收服务，仅允许隔离容器运行，禁止部署为业务服务。"""

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Timer
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api.router import api_router
from app.common.web.exception_handlers import register_exception_handlers
from app.core.config import get_settings
from app.core.redis_client import redis_client
from app.db import model_registry  # noqa: F401
from app.db.base import Base
from app.db.session import engine, get_db
from app.modules.agent.models import AgentRun
from app.modules.auth.models.user import User
from app.modules.auth.repositories import sessions
from app.modules.conversations.models.conversation import Conversation
from app.modules.conversations.models.message import Message
from app.modules.conversations.models.model_call import ModelCallRecord
from app.modules.knowledge.models.document import Document
from app.modules.knowledge.models.document_version import DocumentVersion
from app.modules.knowledge.models.job import Job
from app.modules.knowledge.models.knowledge_base import KnowledgeBase
from app.modules.platform import model_config
from app.modules.platform.models import ModelConfiguration, PlatformAuditLog
from app.modules.rag.answer import create_chat_model
from app.modules.workspaces.models.membership import Membership
from app.modules.workspaces.models.workspace import Workspace


def main():
    """真实路由和认证仅替换数据库命名空间，完成或超时均清理测试数据。"""
    settings = get_settings()
    if os.getenv("PLATFORM_TEST_ISOLATED") != "1" or settings.db_host != "postgres":
        raise SystemExit("仅允许在 productdesk-p8 隔离容器运行")
    schema = "p8_browser_" + uuid4().hex
    tokens = {}
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    test_engine = engine.execution_options(schema_translate_map={None: schema})
    timer = None
    try:
        Base.metadata.create_all(test_engine)
        admin_id, user_id, workspace_id, kb_id, conversation_id, doc_id, version_id = [uuid4() for _ in range(7)]
        with Session(test_engine) as session, session.begin():
            session.add_all(
                [
                    User(id=admin_id, email="browser-admin@example.com", password_hash="test", is_platform_admin=True),
                    User(id=user_id, email="browser-user@example.com", password_hash="test"),
                ]
            )
            session.flush()
            session.add_all(
                [
                    Workspace(id=workspace_id, name="浏览器隔离验收空间", owner_id=user_id),
                    Workspace(name="不应显示的已删除空间", owner_id=user_id, deleted_at=datetime.now(timezone.utc)),
                ]
            )
            session.flush()
            session.add(KnowledgeBase(id=kb_id, name="验收资料", workspace_id=workspace_id))
            session.flush()
            session.add(
                Conversation(
                    id=conversation_id,
                    created_by=user_id,
                    workspace_id=workspace_id,
                    knowledge_base_id=kb_id,
                    mode="agent",
                )
            )
            session.add(
                Document(
                    id=doc_id,
                    workspace_id=workspace_id,
                    knowledge_base_id=kb_id,
                    filename="不得泄露.txt",
                    content_hash="0" * 64,
                    size_bytes=1,
                )
            )
            session.flush()
            session.add(DocumentVersion(id=version_id, document_id=doc_id, object_key="test-only"))
            session.flush()
            session.add(
                Job(
                    workspace_id=workspace_id,
                    document_version_id=version_id,
                    type="parse_document",
                    status="succeeded",
                    progress=100,
                    error_code="PRIVATE_ERROR",
                )
            )
            session.add(
                AgentRun(
                    conversation_id=conversation_id,
                    request_id=uuid4(),
                    workspace_id=workspace_id,
                    knowledge_base_id=kb_id,
                    created_by=user_id,
                    status="completed",
                )
            )
        member_id, second_workspace_id, second_kb_id, second_conversation_id = [uuid4() for _ in range(4)]
        usage_time = datetime.now(timezone.utc)
        with Session(test_engine) as session, session.begin():
            session.add(User(id=member_id, email="browser-member@example.com", password_hash="test"))
            session.flush()
            session.add(Workspace(id=second_workspace_id, name="第二个隔离空间", owner_id=admin_id))
            session.flush()
            session.add_all(
                [
                    Membership(workspace_id=workspace_id, user_id=user_id, role="owner"),
                    Membership(workspace_id=workspace_id, user_id=member_id, role="member"),
                    Membership(workspace_id=second_workspace_id, user_id=admin_id, role="owner"),
                    KnowledgeBase(id=second_kb_id, workspace_id=second_workspace_id, name="第二空间资料"),
                ]
            )
            session.flush()
            session.add(
                Conversation(
                    id=second_conversation_id,
                    created_by=admin_id,
                    workspace_id=second_workspace_id,
                    knowledge_base_id=second_kb_id,
                    mode="knowledge",
                )
            )
            session.flush()
            first_message, second_message = uuid4(), uuid4()
            session.add_all(
                [
                    Message(
                        id=first_message,
                        conversation_id=conversation_id,
                        request_id=uuid4(),
                        position=1,
                        role="assistant",
                        content="PRIVATE_BODY",
                    ),
                    Message(
                        id=second_message,
                        conversation_id=second_conversation_id,
                        request_id=uuid4(),
                        position=1,
                        role="assistant",
                        content="PRIVATE_BODY",
                    ),
                ]
            )
            session.flush()
            for model, total, status, duration in (
                ("known-model", 6, "completed", 10),
                ("known-model", None, "failed", 20),
                ("unknown-model", None, "stopped", 30),
            ):
                session.add(
                    ModelCallRecord(
                        message_id=first_message,
                        workspace_id=workspace_id,
                        run_id=uuid4(),
                        provider="test",
                        model=model,
                        status=status,
                        duration_ms=duration,
                        total_tokens=total,
                        created_at=usage_time,
                    )
                )
            session.add(
                ModelCallRecord(
                    message_id=second_message,
                    workspace_id=second_workspace_id,
                    run_id=uuid4(),
                    provider="test",
                    model="other-space",
                    status="completed",
                    duration_ms=1,
                    total_tokens=999,
                    created_at=usage_time,
                )
            )
            session.add(
                ModelCallRecord(
                    message_id=first_message,
                    workspace_id=workspace_id,
                    run_id=uuid4(),
                    provider="test",
                    model="old-model",
                    status="completed",
                    duration_ms=1,
                    total_tokens=888,
                    created_at=usage_time - timedelta(days=40),
                )
            )
        for role, user in (("admin", admin_id), ("user", user_id), ("member", member_id)):
            tokens[role] = sessions.create_session(redis_client, user, 1, ttl_seconds=300)

        def database():
            with Session(test_engine, expire_on_commit=False) as session:
                yield session

        model_config.SessionLocal = lambda: Session(test_engine, expire_on_commit=False)
        app = FastAPI()
        app.include_router(api_router)
        register_exception_handlers(app)
        app.dependency_overrides[get_db] = database
        server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=8000, access_log=False))

        @app.post("/__model/v1/chat/completions")
        async def fake_model(request: Request):
            """仅测试服务提供的 OpenAI 兼容响应，不调用供应商。"""
            body = await request.json()
            name = body.get("model", "")
            content = "离线连接已响应：" + name
            usage = {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6}
            if not body.get("stream"):
                return JSONResponse(
                    {
                        "id": "fixture",
                        "object": "chat.completion",
                        "created": 1,
                        "model": name,
                        "choices": [
                            {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
                        ],
                        "usage": usage,
                    }
                )

            async def chunks():
                frames = [
                    {
                        "id": "fixture",
                        "object": "chat.completion.chunk",
                        "model": name,
                        "choices": [
                            {"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": None}
                        ],
                    },
                    {
                        "id": "fixture",
                        "object": "chat.completion.chunk",
                        "model": name,
                        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    },
                ]
                if body.get("stream_options", {}).get("include_usage"):
                    frames.append(
                        {
                            "id": "fixture",
                            "object": "chat.completion.chunk",
                            "model": name,
                            "choices": [],
                            "usage": usage,
                        }
                    )
                for frame in frames:
                    yield "data: " + json.dumps(frame) + "\n\n"
                yield "data: [DONE]\n\n"

            return StreamingResponse(chunks(), media_type="text/event-stream")

        @app.get("/__test/runtime-model")
        def runtime_model():
            """通过真实工厂访问测试模型端点，核对切换生效。"""
            runtime = model_config.load_runtime_model()
            token = model_config.current_model.set(runtime)
            model = None
            try:
                model = create_chat_model()
                response = model.invoke("固定验收")
                with Session(test_engine) as session:
                    row = session.get(ModelConfiguration, 1)
                    assert "browser-secret" not in (row.cloud_secret or "")
                    for audit in session.scalars(select(PlatformAuditLog)).all():
                        assert "browser-secret" not in json.dumps(audit.changes)
                return {
                    "provider": runtime.provider,
                    "model": runtime.connection.model,
                    "version": runtime.version,
                    "answer": response.content,
                }
            finally:
                model_config.current_model.reset(token)
                if model is not None:
                    model.http_client.close()
                    asyncio.run(model.http_async_client.aclose())

        @app.get("/__test/session/{role}")
        def test_session(role: str):
            """仅此测试进程装配临时会话，不进入业务路由。"""
            response = RedirectResponse("/platform/users")
            response.set_cookie(settings.session_cookie_name, tokens[role], httponly=True, samesite="lax")
            return response

        @app.get("/__test/usage-scope")
        def usage_scope():
            return {
                "workspace_id": str(workspace_id),
                "other_workspace_id": str(second_workspace_id),
                "usage_time": usage_time.isoformat(),
            }

        @app.post("/__test/revoke-usage")
        def revoke_usage():
            with Session(test_engine) as session, session.begin():
                session.get(Membership, (workspace_id, user_id)).status = "removed"
            return {"revoked": True}

        @app.post("/__test/verify")
        def verify():
            """从数据库核对浏览器产生的两次变更及审计。"""
            with Session(test_engine) as session:
                user = session.get(User, user_id)
                logs = session.scalars(select(PlatformAuditLog).order_by(PlatformAuditLog.created_at)).all()
                assert user.status == "active" and user.session_version == 3
                assert len(logs) == 2
                assert all(log.actor_id == admin_id and log.target_user_id == user_id for log in logs)
                assert [log.reason for log in logs] == ["浏览器停用验收", "浏览器恢复验收"]
            return {"verified": True}

        @app.post("/__test/finish")
        def finish():
            """只停止当前脚本创建的临时服务。"""
            server.should_exit = True
            return {"finished": True}

        app.mount("/assets", StaticFiles(directory="/test-web/assets"))

        @app.get("/{path:path}")
        def frontend(path: str):
            """加载此次构建产物，不拦截或伪造业务 API。"""
            root = Path("/test-web")
            target = (root / path).resolve()
            if target.is_relative_to(root) and target.is_file():
                return FileResponse(target)
            return FileResponse(root / "index.html")

        timer = Timer(240, lambda: setattr(server, "should_exit", True))
        timer.start()
        server.run()
    finally:
        if timer:
            timer.cancel()
        for token in tokens.values():
            sessions.delete_session(redis_client, token)
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        print("PASS: 本次浏览器测试 schema 和会话已清理", flush=True)


if __name__ == "__main__":
    main()
