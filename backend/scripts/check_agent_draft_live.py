"""真实模型草稿验收；--confirm 显式确认本次草稿，结束后仅清理专属测试记录。"""

import argparse
import asyncio
import json
import os
from contextlib import ExitStack, aclosing
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from time import monotonic
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import delete, select

from app.core.prompts import prompt_version
from app.db.session import SessionLocal
from app.modules.agent.schemas import AgentResponse
from app.modules.agent.schemas import TicketDraft as AgentDraft
from app.modules.agent.service import stream_agent
from app.modules.conversations.execution import ExecutionRecorder
from app.modules.knowledge.services import retrieval as retrieval_service
from app.modules.products.services import product as product_service
from app.modules.products.services.product import search_products
from app.modules.rag import answer as model_service
from app.modules.tickets.models.ticket import Ticket
from app.modules.tickets.models.ticket_draft import TicketDraft
from app.modules.tickets.schemas import TicketDraftAction
from app.modules.tickets.services.confirmation import confirm_ticket_draft
from app.modules.tickets.services.draft import save_ticket_draft
from scripts.live_test_support import select_test_scope


class LiveExecutionRecorder(ExecutionRecorder):
    """只输出阶段和耗时，不输出模型输入、业务正文或工具实参。"""

    def __init__(self):
        super().__init__()
        self.tool_names = []
        self.models = set()
        self.transport = []

    def start(self, key, kind):
        super().start(key, kind)
        print(f"阶段开始：{kind}", flush=True)

    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs):
        name = (metadata or {}).get("ls_model_name")
        if isinstance(name, str):
            self.models.add(name)
        super().on_chat_model_start(serialized, messages, run_id=run_id, metadata=metadata, **kwargs)

    def on_tool_start(self, serialized, input_str, *, run_id, **kwargs):
        name = serialized.get("name", "tool")
        if name in {"get_product", "search_products", "search_knowledge", "prepare_ticket"}:
            self.tool_names.append(name)
            print(f"工具：{name}", flush=True)
        super().on_tool_start(serialized, input_str, run_id=run_id, **kwargs)

    def end(self, key, status="completed"):
        with self._lock:
            record = self._records.get(key)
            pending = record is not None and record["status"] is None
            super().end(key, status)
            if pending:
                print(f"阶段结束：{record['kind']} {status} {record['duration_ms']}ms", flush=True)


async def request_shape(request, *, transport):
    """仅诊断模型协议参数，不记录消息正文、URL或请求头。"""
    started = monotonic()
    stages = []
    transport.append(stages)

    async def trace(event, info):
        # info 可能包含请求头或异常原文，禁止写入诊断报告。
        phase, _, status = event.rpartition(".")
        if phase in {
            "connection.connect_tcp",
            "connection.start_tls",
            "http11.send_request_headers",
            "http11.send_request_body",
            "http11.receive_response_headers",
            "http11.receive_response_body",
        } and status in {"complete", "failed"}:
            stages.append({"phase": phase, "status": status, "elapsed_ms": round((monotonic() - started) * 1000)})

    request.extensions["trace"] = trace
    data = json.loads(request.content)
    print(
        "模型请求：",
        {
            "stream": data.get("stream"),
            "max_tokens": data.get("max_tokens"),
            "max_completion_tokens": data.get("max_completion_tokens"),
            "response_format": data.get("response_format", {}).get("type"),
            "tools": len(data.get("tools", [])),
            "bytes": len(request.content),
        },
        flush=True,
    )


async def run_traced(question, scope, recorder):
    """走实际流式入口，保留既有截止时间与模型/工具预算。"""
    texts, draft = [], None
    async with aclosing(stream_agent(question, **scope, execution_callback=recorder)) as events:
        async for name, data in events:
            if name == "delta":
                texts.append(data["text"])
            elif name == "draft":
                draft = AgentDraft.model_validate(data)
    return AgentResponse(answer="".join(texts), draft=draft)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true", help="调用真实模型并保存临时草稿，结束后清理；可能产生费用")
    parser.add_argument("--direct", action="store_true", help="本次运行忽略代理环境变量")
    parser.add_argument("--full", action="store_true", help="开放全部工具，验证查询产品、检索资料和保存草稿")
    parser.add_argument("--confirm", action="store_true", help="确认本次专属草稿并验证重复确认，结束后清理测试工单")
    args = parser.parse_args()
    if not args.run:
        print("运行：uv run python -u -X utf8 -m scripts.check_agent_draft_live --run --direct")
        return
    filters = argparse.Namespace(workspace_id=None, user_id=None, keyword=None)
    with SessionLocal() as session:
        scope, keyword = select_test_scope(session, filters)
    with SessionLocal() as session:
        products = search_products(
            session, workspace_id=scope["workspace_id"], user_id=scope["user_id"], keyword=keyword, limit=5
        )
    assert products, "没有可供测试的产品"
    product = next(product for product in products if product.sku == keyword)
    subject = f"草稿模型验收-{uuid4().hex}"
    print(f"测试产品：{product.name} | {product.sku}；测试标记：{subject}", flush=True)
    print("本次验证全部工具" if args.full else "本次只开放 prepare_ticket", flush=True)
    print("模型仅能保存草稿；测试脚本随后确认本次草稿" if args.confirm else "真实保存草稿，不执行确认建单", flush=True)
    environment = dict(os.environ)
    if args.direct:
        proxy_names = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "OPENAI_PROXY"}
        environment = {key: value for key, value in environment.items() if key.upper() not in proxy_names}
        environment.update(NO_PROXY="*", no_proxy="*")

    retrieved_ids = set()

    def search_test_knowledge(*search_args, **search_scope):
        print("阶段：真实检索知识库", flush=True)
        parents = search_parent_chunks(*search_args, **search_scope)
        retrieved_ids.update(parent.id for parent in parents)
        return parents

    search_parent_chunks = retrieval_service.search_parent_chunks

    def save_test_draft(session, data, **saved_scope):
        # 原样执行真实 Service；先保证测试记录可以被精确清理。
        assert data.subject == subject, "模型未保留专属测试标题，拒绝写入"
        assert saved_scope == scope, "保存草稿的身份范围发生变化"
        if args.full:
            assert data.evidence_ids and set(data.evidence_ids) <= retrieved_ids, "草稿依据必须来自本轮真实检索"
        print("阶段：真实保存草稿", flush=True)
        return save_ticket_draft(session, data, **saved_scope)

    question = (
        f"请现在调用 prepare_ticket 保存一份售后草稿，不要仅回复文字。产品数据库ID：{product.id}，"
        f"产品名称：{product.name}，SKU：{product.sku}。subject 必须原样填写：{subject}。"
        "description 填写：设备无法启动，用户已检查电源，申请售后检查。"
        "本次仅记录用户描述，没有引用资料，evidence_ids 使用空数组。不创建正式售后单。"
    )
    if args.full:
        question = (
            f"请先查询当前空间 SKU 为 {product.sku} 的产品，取得产品数据库 ID，再检索当前知识库的售后服务演示规则，"
            f"最后单独调用 prepare_ticket 保存草稿。subject 必须原样填写：{subject}。"
            "用户描述：设备无法启动，已检查电源，申请售后检查。用户已明确要求生成草稿，不需要再次询问。"
            "evidence_ids 使用本轮知识工具返回的真实依据 UUID，不能填写 [1] 这种引用序号。"
            "资料均为演示内容，只作为验收参考，不要把其他型号的维修步骤断言为本产品适用。"
            "仅保存草稿，不创建正式售后单。"
        )
    create_clients = model_service._http_clients

    def traced_clients():
        clients = create_clients()
        clients["http_async_client"].event_hooks["request"].append(partial(request_shape, transport=recorder.transport))
        return clients

    created_ticket_id = None
    recorder = LiveExecutionRecorder()
    completed = False
    failure_type = None
    try:
        with ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, environment, clear=True))
            stack.enter_context(patch.object(model_service, "_http_clients", side_effect=traced_clients))
            if not args.full:
                stack.enter_context(patch("app.modules.agent.service.create_product_tools", return_value=[]))
                stack.enter_context(patch("app.modules.agent.service.create_knowledge_tools", return_value=[]))
            product_search = stack.enter_context(
                patch.object(product_service, "search_products", wraps=search_products)
            )
            knowledge_search = stack.enter_context(
                patch.object(retrieval_service, "search_parent_chunks", side_effect=search_test_knowledge)
            )
            save = stack.enter_context(patch("app.modules.agent.tools.save_ticket_draft", side_effect=save_test_draft))
            result = asyncio.run(run_traced(question, scope, recorder))
        assert save.call_count == 1, f"预期保存1份草稿，实际调用{save.call_count}次"
        if args.full:
            assert product_search.call_count >= 1 and knowledge_search.call_count >= 1, "模型未执行完整查询流程"
        assert result.draft is not None, "模型未返回已保存的草稿"
        with SessionLocal() as session:
            draft = session.get(TicketDraft, result.draft.id)
            assert draft is not None and draft.subject == subject, "数据库没有对应测试草稿"
            assert draft.status == "pending" and draft.version == result.draft.version == 1
            assert draft.workspace_id == scope["workspace_id"] and draft.created_by == scope["user_id"]
            assert draft.knowledge_base_id == scope["knowledge_base_id"] and draft.product_id == product.id
            assert draft.expires_at > datetime.now(UTC)
            assert draft.evidence_ids == [str(value) for value in result.draft.evidence_ids]
            if not args.full:
                assert draft.evidence_ids == []
            assert session.scalar(select(Ticket.id).where(Ticket.source_draft_id == draft.id)) is None
        print(f"通过：真实模型调用工具 → 保存 1 份 pending 草稿 → 返回编号 {result.draft.id}")
        print("通过：身份、产品、版本、有效期正确；该草稿没有对应正式售后单")
        print(f"回执：{result.answer}")
        if args.full:
            print("通过：真实产品查询 → 真实知识检索 → 使用本轮依据保存草稿")
        if args.confirm:
            with SessionLocal() as session:
                ticket = confirm_ticket_draft(
                    session, TicketDraftAction(version=result.draft.version), **scope, draft_id=result.draft.id
                )
                created_ticket_id = ticket.id
            with SessionLocal() as session:
                repeated = confirm_ticket_draft(
                    session, TicketDraftAction(version=result.draft.version), **scope, draft_id=result.draft.id
                )
                assert repeated.id == created_ticket_id
            with SessionLocal() as session:
                assert session.get(TicketDraft, result.draft.id).status == "confirmed"
                assert list(session.scalars(select(Ticket.id).where(Ticket.source_draft_id == result.draft.id))) == [
                    created_ticket_id
                ]
            print("通过：同一真实模型草稿 → 确认建单 → 重复确认返回同一工单，数据库仅1张")
        print("未验证页面草稿卡片或 HTTP 用户确认接口")
        completed = True
    except Exception as exc:
        failure_type = type(exc).__name__
        raise
    finally:
        trace = recorder.finish("completed" if completed else "failed")
        try:
            output = Path("test-artifacts/model-stability")
            output.mkdir(parents=True, exist_ok=True)
            report = {
                "prompt_version": prompt_version(),
                "tool_names": recorder.tool_names,
                "models": sorted(recorder.models),
                "completed": completed,
                "failure_type": failure_type,
                "full": args.full,
                "confirm": args.confirm,
                "trace": trace.model_dump(mode="json"),
                "transport": recorder.transport,
            }
            (output / f"{subject}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        finally:
            with SessionLocal() as session, session.begin():
                statement = select(TicketDraft.id).where(
                    TicketDraft.subject == subject,
                    TicketDraft.workspace_id == scope["workspace_id"],
                    TicketDraft.knowledge_base_id == scope["knowledge_base_id"],
                    TicketDraft.created_by == scope["user_id"],
                )
                ids = list(session.scalars(statement))
                if ids:
                    if created_ticket_id is not None:
                        session.execute(
                            delete(Ticket).where(
                                Ticket.id == created_ticket_id,
                                Ticket.source_draft_id.in_(ids),
                                Ticket.subject == subject,
                                Ticket.created_by == scope["user_id"],
                            )
                        )
                    assert session.scalar(select(Ticket.id).where(Ticket.source_draft_id.in_(ids))) is None, (
                        "发现异常正式售后单，保留测试草稿供排查，不自动删除售后单"
                    )
                    session.execute(delete(TicketDraft).where(TicketDraft.id.in_(ids)))
            print("已清理本次专属测试草稿；未修改现有产品、资料、对话或售后单")


if __name__ == "__main__":
    main()
