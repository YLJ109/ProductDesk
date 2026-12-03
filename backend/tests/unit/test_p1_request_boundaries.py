"""P1接收限额与流式授权回归；直接驱动无I/O边界，不创建网络或事件循环。"""

from contextlib import nullcontext
from unittest.mock import MagicMock, patch
from uuid import uuid4

import fastapi.dependencies.utils as dependency_utils
import pytest
import starlette.formparsers as parser
from fastapi import FastAPI, UploadFile
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse

from app.common.web import dependencies
from app.common.web.body_limit import RequestBodyLimitMiddleware
from app.common.web.dependencies import require_current_user
from app.db.session import get_db
from app.modules.auth.exceptions import LoginRequiredError
from app.modules.auth.schemas.auth import CurrentUserResponse
from app.modules.knowledge.api import knowledge_bases
from app.modules.knowledge.schemas.knowledge_base import KnowledgeBaseAnswerSource
from tests.unit.legacy import check_conversation_stream as stream_checks


def complete(coroutine):
    """边界替身应立即完成；遇真实I/O立即失败，不能悄悄连接服务。"""
    try:
        coroutine.send(None)
    except StopIteration as result:
        return result.value
    finally:
        coroutine.close()
    raise AssertionError("离线边界意外等待真实I/O")


def request(app, chunks, *, headers=(), path="/upload", method="POST"):
    """分块驱动真实ASGI应用，记录响应及实际消费次数。"""
    incoming = iter(chunks)
    sent, reads = [], []
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "scheme": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "root_path": "",
        "query_string": b"",
        "headers": list(headers),
        "server": ("test", 80),
        "client": ("test", 1),
    }

    async def receive():
        reads.append(True)
        return next(incoming)

    async def send(message):
        sent.append(message)

    complete(app(scope, receive, send))
    return sent, len(reads)


async def consume(scope, receive, send):
    """真实Request读取收到的分块，不调用业务服务。"""
    data = await Request(scope, receive).body()
    await JSONResponse({"bytes": len(data)})(scope, receive, send)


@pytest.mark.parametrize("declared", [None, b"1"])
def test_actual_chunk_limit_overrides_missing_or_false_length(declared):
    chunks = [{"type": "http.request", "body": b"1234", "more_body": True}] * 3
    headers = [] if declared is None else [(b"content-length", declared)]
    sent, reads = request(RequestBodyLimitMiddleware(consume, 6), chunks, headers=headers)
    assert sent[0]["status"] == 413
    assert reads == 2  # 不继续吸收剩余请求体。


@pytest.mark.parametrize("lengths,status", [([b"7"], 413), ([b"-1"], 400), ([b"bad"], 400), ([b"1", b"2"], 400)])
def test_invalid_or_oversized_declared_length_never_reads_body(lengths, status):
    sent, reads = request(RequestBodyLimitMiddleware(consume, 6), [], headers=[(b"content-length", v) for v in lengths])
    assert sent[0]["status"] == status
    assert reads == 0


def test_exact_limit_and_disconnect_are_not_misreported():
    app = RequestBodyLimitMiddleware(consume, 6)
    sent, _ = request(app, [{"type": "http.request", "body": b"123456", "more_body": False}])
    assert sent[0]["status"] == 200

    with pytest.raises(ClientDisconnect):
        request(app, [{"type": "http.disconnect"}])


@pytest.mark.parametrize("file_count,status", [(1, 200), (2, 400)])
def test_real_multipart_parser_enforces_file_count(file_count, status):
    app = FastAPI(form_limits={"max_files": 1, "max_fields": 2, "max_part_size": 64})

    @app.post("/upload")
    async def upload(file: UploadFile):
        return {"name": file.filename}

    body = (
        b"".join(
            b'--review\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\nx\r\n'
            for _ in range(file_count)
        )
        + b"--review--\r\n"
    )
    sent, _ = request(
        RequestBodyLimitMiddleware(app, 1024),
        [{"type": "http.request", "body": body, "more_body": False}],
        headers=[(b"content-type", b"multipart/form-data; boundary=review")],
    )
    assert sent[0]["status"] == status


def test_real_multipart_overflow_precedes_endpoint():
    app = FastAPI()
    called = []

    @app.post("/upload")
    async def upload(file: UploadFile):
        called.append(True)
        return {}

    body = b'--review\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n' + b"x" * 100
    sent, _ = request(
        RequestBodyLimitMiddleware(app, 64),
        [{"type": "http.request", "body": body, "more_body": True}],
        headers=[(b"content-type", b"multipart/form-data; boundary=review")],
    )
    assert sent[0]["status"] == 413
    assert not called


@pytest.mark.parametrize("suffix", ["ask", "ask/stream"])
def test_retired_routes_cannot_invoke_models(suffix):
    app = FastAPI()
    app.include_router(knowledge_bases.router, prefix="/api/v1")

    async def user():
        return CurrentUserResponse(id=uuid4(), email="reader@example.com")

    app.dependency_overrides[require_current_user] = user
    with (
        patch.object(knowledge_bases.retrieval_service, "answer_knowledge_base") as answer,
        patch.object(knowledge_bases.retrieval_service, "prepare_answer_sources") as search,
    ):
        sent, _ = request(app, [], path=f"/api/v1/workspaces/{uuid4()}/knowledge-bases/{uuid4()}/{suffix}")
    assert sent[0]["status"] == 410
    assert dict(sent[0]["headers"])[b"cache-control"] == b"no-store"
    answer.assert_not_called()
    search.assert_not_called()


@pytest.fixture
def stream_case(monkeypatch):
    """复用已有编排夹具，只替换线程池/取消域，不模拟流式编排代码。"""
    case = stream_checks.StreamTests()
    # 手动复用异步 TestCase 时没有 runner；这些清理全为同步 patch.stop。
    case._callCleanup = lambda function, *args, **kwargs: function(*args, **kwargs)
    original_check = knowledge_bases.retrieval_service.check_answer_sources
    case.setUp()

    async def inline(function, *args):
        return function(*args)

    monkeypatch.setattr(case.module, "run_in_threadpool", inline)
    monkeypatch.setattr(case.module, "CancelScope", lambda **kwargs: nullcontext())
    try:
        yield case
    finally:
        assert case.doCleanups()
        assert knowledge_bases.retrieval_service.check_answer_sources is original_check


@pytest.mark.parametrize("mode", ["knowledge", "agent"])
def test_revocation_sends_no_business_events(stream_case, mode):
    case = stream_case
    case.turn.mode = mode
    source = KnowledgeBaseAnswerSource(id=uuid4(), version_id=uuid4(), number=1, title="资料", content="受限正文")
    case.sources.return_value = [source]

    async def agent(*args, **kwargs):
        yield "sources", [source.model_dump(mode="json")]
        yield "delta", {"text": "受限正文"}
        yield "draft", {"id": str(uuid4())}

    case.mock(case.module, "stream_agent", agent)
    case.check.side_effect = RuntimeError("权限或版本变化")

    async def collect():
        return [event async for event in case.stream()]

    with patch.object(case.module.logger, "exception"):
        events = complete(collect())
    assert any("event: error" in event for event in events)
    assert not any(f"event: {name}" in event for event in events for name in ("sources", "delta", "draft", "done"))
    assert case.finish.call_args.kwargs["content"] == ""
    assert case.finish.call_args.kwargs["ticket_draft_id"] is None


def test_success_checks_before_first_business_event_and_keeps_order(stream_case):
    case = stream_case

    async def collect():
        events = []
        async for event in case.stream():
            if any(f"event: {name}" in event for name in ("sources", "delta")):
                case.check.assert_called_once()
            events.append(event)
        return events

    events = complete(collect())
    names = [event.splitlines()[0] for event in events]
    assert names.index("event: sources") < names.index("event: delta") < names.index("event: done")
    assert case.finish.call_args.kwargs["content"] == "第一段第二段"


def test_cancel_during_generation_discards_buffer_and_closes_model(stream_case):
    case = stream_case
    case.turn.mode = "agent"
    closed = []

    async def agent(*args, **kwargs):
        try:
            yield "delta", {"text": "尚未核验"}
            raise GeneratorExit
        finally:
            closed.append(True)

    case.mock(case.module, "stream_agent", agent)

    async def collect():
        return [event async for event in case.stream()]

    with pytest.raises(GeneratorExit):
        complete(collect())
    assert closed == [True]
    assert case.finish.call_args.kwargs["status"] == "stopped"
    assert case.finish.call_args.kwargs["content"] == ""


def test_failed_model_never_sends_partial_content(stream_case):
    case = stream_case

    async def broken(*args, **kwargs):
        yield "尚未核验"
        raise RuntimeError("provider failure")

    case.mock(case.module, "stream_answer", broken)

    async def collect():
        return [event async for event in case.stream()]

    with patch.object(case.module.logger, "exception"):
        events = complete(collect())
    assert not any("event: delta" in event or "event: sources" in event for event in events)
    assert case.finish.call_args.kwargs["content"] == ""


def test_overflow_closes_already_opened_multipart_tempfile(monkeypatch):
    """跨分块超限时，真实解析器必须关闭先前已创建的临时文件。"""

    files = []
    original = parser.SpooledTemporaryFile

    def tracked(*args, **kwargs):
        file = original(*args, **kwargs)
        files.append(file)
        return file

    monkeypatch.setattr(parser, "SpooledTemporaryFile", tracked)
    app = FastAPI()

    @app.post("/upload")
    async def upload(file: UploadFile):
        return {}

    header = b'--review\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\nx'
    sent, _ = request(
        RequestBodyLimitMiddleware(app, 128),
        [
            {"type": "http.request", "body": header, "more_body": True},
            {"type": "http.request", "body": b"x" * 129, "more_body": True},
        ],
        headers=[(b"content-type", b"multipart/form-data; boundary=review")],
    )
    assert sent[0]["status"] == 413
    assert files and all(file.closed for file in files)


@pytest.mark.parametrize("authenticated,csrf,status", [(False, True, 401), (True, False, 403), (True, True, 410)])
@pytest.mark.parametrize("suffix", ["ask", "ask/stream"])
def test_retirement_preserves_real_auth_and_csrf(monkeypatch, authenticated, csrf, status, suffix):
    """运行真实认证依赖，只替换会话仓储和线程调度，不外连Redis/SQL。"""

    async def inline(function, *args, **kwargs):
        return function(*args, **kwargs)

    async def database():
        return MagicMock()

    app = FastAPI()
    app.include_router(knowledge_bases.router, prefix="/api/v1")
    app.dependency_overrides[get_db] = database
    monkeypatch.setattr(dependency_utils, "run_in_threadpool", inline)
    user = CurrentUserResponse(id=uuid4(), email="reader@example.com")
    with (
        patch.object(dependencies.session_service, "get_current_user", return_value=user) as login,
        patch.object(dependencies.session_service, "get_session_csrf", return_value="x" * 43),
    ):
        if not authenticated:
            login.side_effect = LoginRequiredError("失效")
        headers = [(b"x-csrf-token", b"x" * 43)] if csrf else []
        sent, _ = request(
            app, [], headers=headers, path=f"/api/v1/workspaces/{uuid4()}/knowledge-bases/{uuid4()}/{suffix}"
        )
    assert sent[0]["status"] == status


@pytest.mark.parametrize("fields,status", [([b"x", b"y"], 200), ([b"x", b"y", b"z"], 400), ([b"x" * 65], 400)])
def test_real_multipart_limits_non_file_fields(fields, status):
    """文件之外的附加字段也必须有数量与长度限制。"""
    app = FastAPI(form_limits={"max_files": 1, "max_fields": 2, "max_part_size": 64})

    @app.post("/upload")
    async def upload(file: UploadFile):
        return {}

    body = b'--review\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\nx\r\n'
    body += (
        b"".join(
            b'--review\r\nContent-Disposition: form-data; name="extra"\r\n\r\n' + value + b"\r\n" for value in fields
        )
        + b"--review--\r\n"
    )
    sent, _ = request(
        RequestBodyLimitMiddleware(app, 1024),
        [{"type": "http.request", "body": body, "more_body": False}],
        headers=[(b"content-type", b"multipart/form-data; boundary=review")],
    )
    assert sent[0]["status"] == status


def test_retired_openapi_declares_gone_instead_of_success():
    """退役端点的机器契约也必须标识410，不再宣传200问答成功。"""
    app = FastAPI()
    app.include_router(knowledge_bases.router)
    for suffix in ("ask", "ask/stream"):
        operation = app.openapi()["paths"][
            f"/workspaces/{{workspace_id}}/knowledge-bases/{{knowledge_base_id}}/{suffix}"
        ]["post"]
        assert operation["deprecated"] is True
        assert "410" in operation["responses"]
        assert "200" not in operation["responses"]
