"""评测口径和调用前预算的可重复边界验证。"""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from app.modules.conversations.budget import CallBudget, ModelBudgetExceeded, reported_cost
from app.modules.conversations.usage import ModelUsageRecorder
from scripts.evaluate_after_sales import DATA, retrieval_metrics


def test_metric_deduplicates_and_uses_relevant_denominator():
    """多个子片段命中同文档不能提高Recall。"""
    assert retrieval_metrics(["a", "a", "b"], ["a", "c"]) == {"recall": 0.5, "mrr": 1}
    assert retrieval_metrics(["x", "b"], ["b"]) == {"recall": 1, "mrr": 0.5}
    assert retrieval_metrics([], ["b"]) == {"recall": 0, "mrr": 0}
    assert retrieval_metrics(["a"], [])["recall"] is None


def test_dataset_has_valid_labels_and_disjoint_queries():
    """固定集合的来源合法、问句唯一，越权和失效资料不能成为正例。"""
    data = json.loads(DATA.read_text(encoding="utf-8"))
    allowed = {d["id"] for d in data["documents"] if d["published"] and d["workspace"] == "allowed"}
    cases = data["cases"]
    assert len({c["id"] for c in cases}) == len(cases)
    assert len({c["query"] for c in cases}) == len(cases)
    assert all(set(c["relevant"]) <= allowed for c in cases)
    assert any(c.get("boundary") for c in cases)
    assert any(not c["answerable"] and not c.get("boundary") for c in cases)


def test_budget_rejects_before_model_and_deduplicates():
    """通过真实LangChain回调链验证阻止模型执行，而非只测计数器。"""
    budget = CallBudget(10)
    recorder = ModelUsageRecorder("test", "fake", budget=budget, max_output_tokens=20)
    model = FakeListChatModel(responses=["must not generate"])
    with patch.object(FakeListChatModel, "_call", side_effect=AssertionError("模型不应被调用")):
        with pytest.raises(ModelBudgetExceeded):
            model.invoke("测试", config={"callbacks": [recorder]})
    assert not recorder.finish()


def test_concurrent_reservations_are_atomic():
    """预算只容纳一笔，八个并发只能一个成功。"""
    budget = CallBudget(300)

    def attempt(_):
        try:
            budget.reserve(uuid4(), 20, 20)
            return True
        except ModelBudgetExceeded:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(8))) == 1
    assert budget.units == 296


def test_duplicate_callback_and_cost_boundary():
    """相同回调不重复收费；单价为明确测试值，不是供应商报价。"""
    budget = CallBudget(10000, prices=(1, 2), max_cost="0.0005")
    run = uuid4()
    budget.reserve(run, 100, 50)
    budget.reserve(run, 100, 50)
    assert budget.units == 406
    with pytest.raises(ModelBudgetExceeded):
        budget.reserve(uuid4(), 100, 50)
    assert reported_cost(100, 50, (1, 2)) == Decimal("0.0002")
    assert reported_cost(None, 50, (1, 2)) is None
    assert reported_cost(100, 50, None) is None


@pytest.mark.parametrize("prices", [(-1, 1), (1, float("nan")), (float("inf"), 1)])
def test_invalid_prices_rejected(prices):
    """不能用负数或非有限值绕过预算。"""
    with pytest.raises(ValueError):
        CallBudget(10000, prices=prices)


def test_missing_prices_fail_closed_when_cost_cap_enabled():
    with pytest.raises(ModelBudgetExceeded, match="未配置价格"):
        CallBudget(10000, max_cost=1)


def test_parent_overfetch_deduplicates_filters_and_caps():
    """重复父片段与非授权候选不能占用最终返回位置。"""
    from types import SimpleNamespace

    from langchain_core.documents import Document

    from app.modules.rag import vector_store

    first, second, third, forbidden = [uuid4() for _ in range(4)]
    children = [
        Document(page_content="x", metadata={"parent_id": str(p)}) for p in (first, first, forbidden, second, third)
    ]
    with (
        patch.object(vector_store, "get_settings", return_value=SimpleNamespace(rag_fetch_multiplier=3)),
        patch.object(vector_store, "search_document_chunks", return_value=children) as search,
    ):
        result = vector_store.search_parent_ids(
            workspace_id=uuid4(),
            knowledge_base_id=uuid4(),
            version_ids=[uuid4()],
            parent_ids=[first, second, third],
            query="卡纸",
            top_k=2,
            store=object(),
        )
    assert search.call_args.kwargs["top_k"] == 6
    assert result == [first, second]


def test_bound_output_limit_is_reserved():
    """改写绑定上限高于网页模型配置时，仍需在模型调用前拒绝。"""
    from langchain_core.messages import HumanMessage

    budget = CallBudget(900)
    recorder = ModelUsageRecorder("test", "fake", budget=budget, max_output_tokens=8)
    with pytest.raises(ModelBudgetExceeded):
        recorder.on_chat_model_start(
            {}, [[HumanMessage(content="x")]], run_id=uuid4(), invocation_params={"max_tokens": 1024}
        )
    assert budget.units == 0


def test_tool_artifacts_do_not_consume_model_input_budget():
    """同样的模型可见正文，附带完整引用正文不应导致预算提前耗尽。"""
    budget = CallBudget(4000)
    recorder = ModelUsageRecorder("test", "fake", budget=budget, max_output_tokens=256)
    question = HumanMessage(content="请整理卡纸工单")
    answer = AIMessage(content="", tool_calls=[{"name": "search_knowledge", "args": {"query": "卡纸"}, "id": "call-1"}])
    result = ToolMessage(content="[1] 卡纸时先确认位置。", tool_call_id="call-1")
    recorder.on_chat_model_start({}, [[question, answer, result]], run_id=uuid4())
    first_units = budget.units
    result.artifact = {"sources": [{"content": "仅供引用预览的长正文" * 4000}]}
    result.response_metadata = {"internal": "不发送给模型的调试信息" * 1000}
    recorder.on_chat_model_start({}, [[question, answer, result]], run_id=uuid4())
    assert budget.units == first_units * 2


def test_model_visible_tool_content_and_definitions_still_consume_budget():
    """不能为了去掉附加结果而漏算正文、工具定义及中文UTF-8字节。"""
    for messages, params in (
        ([ToolMessage(content="卡纸" * 2000, tool_call_id="call-1")], {}),
        ([HumanMessage(content="你好")], {"tools": [{"description": "工具说明" * 2000}]}),
        ([AIMessage(content="", tool_calls=[{"name": "tool", "args": {"text": "卡纸" * 2000}, "id": "1"}])], {}),
    ):
        budget = CallBudget(4000)
        recorder = ModelUsageRecorder("test", "fake", budget=budget, max_output_tokens=256)
        with pytest.raises(ModelBudgetExceeded):
            recorder.on_chat_model_start({}, [messages], run_id=uuid4(), invocation_params=params)
        assert budget.units == 0


def test_budget_rejection_logs_counts_without_message_content(caplog):
    """超限可定位到累计量与下一次预留，不泄露输入正文。"""
    budget = CallBudget(100)
    recorder = ModelUsageRecorder("test", "fake", budget=budget, max_output_tokens=256)
    with pytest.raises(ModelBudgetExceeded, match="累计处理量"):
        recorder.on_chat_model_start({}, [[HumanMessage(content="private-question")]], run_id=uuid4())
    assert "model_budget_rejected" in caplog.text
    assert "next_input_bytes=" in caplog.text and "max_units=100" in caplog.text
    assert "private-question" not in caplog.text
    assert budget.units == 0 and not recorder.finish()


def test_agent_tool_loop_keeps_artifact_without_false_budget_rejection():
    """真实图和工具回调链：大引用附件仍返回前端，但不挤占最终回复预算。"""
    from app.modules.agent import graph, service
    from tests.unit.legacy.check_agent_stream import RoutedTestModel

    source = {"number": 1, "id": str(uuid4()), "content": "用于引用预览的内部正文" * 4000}

    @tool(response_format="content_and_artifact")
    def search_knowledge(query: str) -> tuple[str, dict]:
        """检索测试卡纸依据。"""
        return "[1] 先确认卡纸位置。", {"sources": [source]}

    model = RoutedTestModel(
        route_intent="knowledge",
        responses=[
            AIMessage(content="", tool_calls=[{"name": "search_knowledge", "args": {"query": "卡纸"}, "id": "s1"}]),
            AIMessage(content="请提供卡纸位置和屏幕提示。[1]"),
        ],
    )
    budget = CallBudget(64000)
    recorder = ModelUsageRecorder("test", "fake", budget=budget, max_output_tokens=2048)

    async def collect():
        return [
            event
            async for event in service.stream_agent(
                "设备反复卡纸",
                workspace_id=uuid4(),
                user_id=uuid4(),
                knowledge_base_id=uuid4(),
                usage_callback=recorder,
            )
        ]

    with (
        patch.object(service, "create_chat_model", return_value=model),
        patch.object(graph, "create_chat_model", return_value=model),
        patch.object(service, "create_knowledge_tools", return_value=[search_knowledge]),
    ):
        events = asyncio.run(collect())
    assert ("sources", [source]) in events
    # 预算通过不代表自由回答通过依据校验；不把附件预览冒充模型实际依据。
    assert "暂未生成可核验" in "".join(data["text"] for name, data in events if name == "delta")
    assert len(recorder.finish()) == 2
    assert 0 < budget.units < 64000


def test_citation_bounds_do_not_claim_semantic_accuracy():
    from scripts.evaluate_after_sales import citation_metrics

    assert citation_metrics("处理方法[1][99]", 3)["invalid_citations"] == [99]
    assert not citation_metrics("没有证据", 3)["has_citations"]
    assert citation_metrics("方法[2]", 2)["citation_indices_valid"]
