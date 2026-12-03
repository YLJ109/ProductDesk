"""评测流程自身的离线回归，不连接模型、数据库或Milvus。"""

import asyncio
import copy
import hashlib
import json
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessageChunk

from scripts import benchmark_models
from scripts.evaluate_after_sales import DATA, answer_metrics, prepare_answer_cases, summarize, validate_dataset


@pytest.fixture
def dataset():
    return {
        "version": "test-v2",
        "documents": [{"id": "d1", "text": "打印机脱机时核对连接。", "workspace": "allowed", "published": True}],
        "cases": [
            {
                "id": "holdout-test",
                "split": "holdout",
                "query": "怎么排查脱机？",
                "answerable": True,
                "relevant": ["d1"],
                "required_terms": [],
                "evaluate_answer": True,
                "history": [["human", "设备显示脱机。"], ["ai", "请先确认连接方式。"]],
                "expected_facts": [{"text": "核对连接。", "source_ids": ["d1"]}],
            }
        ],
    }


@pytest.fixture
def retrieval(dataset):
    return {
        "dataset": dataset["version"],
        "dataset_sha256": "test-sha",
        "selected_on_dev": "baseline",
        "profiles": [
            {
                "name": "baseline",
                "rows": [
                    {
                        "id": "holdout-test",
                        "query": dataset["cases"][0]["query"],
                        "found": ["d1"],
                        "retrieved_context": "[1] 核对连接。",
                    }
                ],
            }
        ],
    }


def test_v2_preserves_old_cases_and_has_new_unreviewed_holdout():
    old = json.loads(DATA.read_text(encoding="utf-8"))
    new = json.loads(DATA.with_name("after-sales-v2.json").read_text(encoding="utf-8"))
    result = validate_dataset(new)
    assert result["cases"] == 60 and result["multi_turn"] == 6
    assert new["documents"] == old["documents"]
    for previous, current in zip(old["cases"], new["cases"], strict=False):
        assert all(current[key] == value for key, value in previous.items())
    added = new["cases"][len(old["cases"]) :]
    assert sum(c["split"] == "dev" for c in added) == 12
    assert sum(c["split"] == "holdout" for c in added) == 12
    assert all(c["annotation_status"] == "pending_independent_review" for c in added)
    assert sum(c["evaluate_answer"] for c in new["cases"]) == 6


def test_dataset_rejects_duplicate_questions_and_forbidden_labels(dataset):
    invalid = copy.deepcopy(dataset)
    invalid["cases"].append(copy.deepcopy(invalid["cases"][0]))
    with pytest.raises(ValueError, match="重复"):
        validate_dataset(invalid)
    invalid = copy.deepcopy(dataset)
    invalid["documents"][0]["workspace"] = "forbidden"
    with pytest.raises(ValueError, match="越权"):
        validate_dataset(invalid)


def test_v3_freeze_preserves_corpus_and_selects_only_new_questions():
    """防止评测悄悄换源或重新抽取已经看过的回答题。"""
    directory = DATA.parent
    old = json.loads((directory / "after-sales-v2.json").read_text(encoding="utf-8"))
    path = directory / "after-sales-v3.json"
    new = json.loads(path.read_text(encoding="utf-8"))
    freeze = json.loads((directory / "results/grounding-v3-freeze.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(path.read_bytes()).hexdigest() == freeze["dataset_sha256"]
    assert validate_dataset(new)["cases"] == 72
    assert new["documents"] == old["documents"]
    old_ids = {c["id"] for c in old["cases"]}
    old_queries = {c["query"] for c in old["cases"]}
    for previous, current in zip(old["cases"], new["cases"], strict=False):
        assert all(current[key] == value for key, value in previous.items() if key != "evaluate_answer")
        assert current["evaluate_answer"] is False
    selected = [c for c in new["cases"] if c["evaluate_answer"]]
    assert [c["id"] for c in selected] == freeze["new_holdout_ids"]
    assert len(selected) == 6
    assert all(c["split"] == "holdout" and c["id"] not in old_ids for c in selected)
    assert all(c["query"] not in old_queries for c in selected)
    assert all(c["annotation_status"] == "pending_independent_review" for c in selected)


def test_actual_context_and_history_are_used_instead_of_document_fulltext(retrieval, dataset):
    result = prepare_answer_cases(retrieval, dataset, "test-sha")[0]
    assert result["context"] == "[1] 核对连接。"
    assert dataset["documents"][0]["text"] not in result["context"]
    assert result["history"] == dataset["cases"][0]["history"]
    assert result["source_count"] == 1


def test_fulltext_proxy_requires_explicit_opt_in(retrieval, dataset):
    del retrieval["profiles"][0]["rows"][0]["retrieved_context"]
    with pytest.raises(ValueError, match="缺少实际检索片段"):
        prepare_answer_cases(retrieval, dataset, "test-sha")
    result = prepare_answer_cases(retrieval, dataset, "test-sha", allow_fulltext_proxy=True)[0]
    assert result["context_scope"] == "document_fulltext_proxy"


@pytest.mark.parametrize("change", ["hash", "version", "missing", "duplicate", "question", "forbidden"])
def test_preflight_rejects_inconsistent_report(retrieval, dataset, change):
    rows = retrieval["profiles"][0]["rows"]
    if change == "hash":
        retrieval["dataset_sha256"] = "other"
    elif change == "version":
        retrieval["dataset"] = "other"
    elif change == "missing":
        rows.clear()
    elif change == "duplicate":
        rows.append(copy.deepcopy(rows[0]))
    elif change == "question":
        rows[0]["query"] = "被替换的问题"
    else:
        rows[0]["found"] = ["forbidden"]
    with pytest.raises(ValueError):
        prepare_answer_cases(retrieval, dataset, "test-sha")


def test_completion_citation_and_semantics_are_separate():
    metrics = answer_metrics("说明[99]", status="completed", finish_reason="length", source_count=1, required_terms=[])
    assert metrics["generation_complete"] is False and metrics["truncated"] is True
    assert metrics["citation_check"]["invalid_citations"] == [99]
    assert metrics["term_coverage_proxy"] is None and metrics["semantic_support"] is None
    metrics = answer_metrics("说明[1]", status="completed", finish_reason=None, source_count=1, required_terms=["说明"])
    assert metrics["generation_complete"] is None and metrics["citation_check"]["citation_indices_valid"]
    assert metrics["human_review_status"] == "pending"
    assert summarize([], "dev")["recall_at_3"] is None


def test_bad_report_is_rejected_before_loading_any_runtime(tmp_path, retrieval, dataset):
    data_path, report_path = tmp_path / "data.json", tmp_path / "retrieval.json"
    data_path.write_text(json.dumps(dataset), encoding="utf-8")
    report_path.write_text(json.dumps(retrieval), encoding="utf-8")
    with patch.object(benchmark_models, "load_runtime_model", side_effect=AssertionError("不能加载模型")):
        with pytest.raises(ValueError, match="SHA256"):
            asyncio.run(benchmark_models.benchmark(report_path, dataset_path=data_path, answers_only=True))


@pytest.mark.parametrize("count", [6, 7])
def test_answer_sample_cap_is_enforced_before_model_loading(tmp_path, retrieval, dataset, count):
    """六个不同样本允许；七个即使标签和哈希正确，也不能进入模型加载。"""
    template = dataset["cases"][0]
    dataset["cases"] = [dict(copy.deepcopy(template), id=f"case-{i}", query=f"脱机排查问题{i}") for i in range(count)]
    retrieval["profiles"][0]["rows"] = [
        {"id": case["id"], "query": case["query"], "found": ["d1"], "retrieved_context": "[1] 核对连接。"}
        for case in dataset["cases"]
    ]
    if count == 6:
        assert len(prepare_answer_cases(retrieval, dataset, "test-sha")) == 6
        return
    data_path, report_path = tmp_path / "data.json", tmp_path / "retrieval.json"
    data_path.write_text(json.dumps(dataset), encoding="utf-8")
    retrieval["dataset_sha256"] = hashlib.sha256(data_path.read_bytes()).hexdigest()
    report_path.write_text(json.dumps(retrieval), encoding="utf-8")
    with patch.object(benchmark_models, "load_runtime_model") as runtime:
        with pytest.raises(ValueError, match="1至6"):
            asyncio.run(benchmark_models.benchmark(report_path, dataset_path=data_path, answers_only=True))
    runtime.assert_not_called()


@pytest.mark.parametrize("outcome", ["length", "stop", "unknown", "partial_failure", "empty_context"])
def test_answer_runner_preserves_history_partial_text_and_length_limit(
    tmp_path, monkeypatch, retrieval, dataset, outcome
):
    monkeypatch.chdir(tmp_path)
    data_path, report_path = tmp_path / "data.json", tmp_path / "retrieval.json"
    data_path.write_text(json.dumps(dataset), encoding="utf-8")
    retrieval["dataset_sha256"] = hashlib.sha256(data_path.read_bytes()).hexdigest()
    if outcome == "empty_context":
        retrieval["profiles"][0]["rows"][0]["retrieved_context"] = ""
    report_path.write_text(json.dumps(retrieval), encoding="utf-8")
    seen = []

    class Model:
        def bind(self, **kwargs):
            assert kwargs == {"max_tokens": 1024}
            return self

        async def astream(self, prompt, config):
            seen.extend(prompt)
            yield AIMessageChunk(content="核对连接[1]")
            if outcome == "partial_failure":
                raise RuntimeError("private-error-text")
            metadata = {} if outcome == "unknown" else {"finish_reason": outcome}
            yield AIMessageChunk(content="", response_metadata=metadata)

    @asynccontextmanager
    async def scope():
        yield

    runtime = SimpleNamespace(provider="test", connection=SimpleNamespace(model="fake"))
    with (
        patch.object(
            benchmark_models,
            "get_settings",
            return_value=SimpleNamespace(model_token_prices={}, model_turn_max_cost=None),
        ),
        patch.object(benchmark_models, "load_runtime_model", return_value=runtime),
        patch.object(benchmark_models, "create_chat_model", return_value=Model()) as factory,
        patch.object(benchmark_models, "model_runtime_scope", scope),
    ):
        report = asyncio.run(benchmark_models.benchmark(report_path, dataset_path=data_path, answers_only=True))
    row = report["samples"][0]
    assert len(report["samples"]) == 1 and not report["concurrency"]
    assert row["max_output_tokens"] == 1024 and row["human_review_status"] == "pending"
    assert row["reported_cost"] is None
    if outcome == "empty_context":
        factory.assert_not_called()
        assert row["finish_reason"] == "local_no_context"
    else:
        assert any(m.content == "设备显示脱机。" for m in seen)
        assert row["raw_answer"] == "核对连接[1]"
        assert row["grounding_accepted"] is False
        assert (
            row["generation_complete"]
            == ({"length": False, "stop": True, "unknown": None, "partial_failure": False}[outcome])
        )
    if outcome == "partial_failure":
        assert row["status"] == "failed" and row["error_type"] == "RuntimeError"
        assert "private-error-text" not in json.dumps(report)
    assert len(list(Path("evals/results").glob("model_*/result.json"))) == 1


def test_v4_new_samples_have_consistent_counts_and_frozen_hash():
    """只把六道新题送去回答，历史题和冻结证据保持可追溯。"""
    directory = DATA.parent
    path = directory / "after-sales-v4.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    old = json.loads((directory / "after-sales-v3.json").read_text(encoding="utf-8"))
    freeze = json.loads((directory / "results/grounding-v4-freeze.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(path.read_bytes()).hexdigest() == freeze["dataset_sha256"]
    assert data["documents"] == old["documents"]
    assert validate_dataset(data)["cases"] == 78
    assert data["annotation"]["previous_cases"] == len(old["cases"]) == 72
    selected = [c for c in data["cases"] if c["evaluate_answer"]]
    assert len(selected) == data["annotation"]["new_cases"] == 6
    assert [c["id"] for c in selected] == freeze["new_holdout_ids"]
    assert not {c["query"] for c in selected} & {c["query"] for c in old["cases"]}
    for previous, current in zip(old["cases"], data["cases"], strict=False):
        assert all(current[key] == value for key, value in previous.items() if key != "evaluate_answer")
        assert not current["evaluate_answer"]


def test_final_dataset_freeze_selects_new_questions():
    directory = DATA.parent
    path = directory / "after-sales-v6.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    freeze = json.loads((directory / "results/grounding-v6-freeze.json").read_text(encoding="utf-8"))
    assert hashlib.sha256(path.read_bytes()).hexdigest() == freeze["dataset_sha256"]
    assert validate_dataset(data)["cases"] == 90
    selected = [c["id"] for c in data["cases"] if c["evaluate_answer"]]
    assert selected == freeze["selected_ids"] and len(selected) == 6
    assert all(key.startswith("v6-holdout-") for key in selected)


def test_structured_context_counts_real_sources_not_document_numbering(retrieval, dataset):
    context = json.dumps({"sources": [{"number": 1, "content": "正文\n[99]示例编号"}]}, ensure_ascii=False)
    retrieval["profiles"][0]["rows"][0]["retrieved_context"] = context
    case = prepare_answer_cases(retrieval, dataset, "test-sha")[0]
    assert case["source_count"] == 1 and case["context"] == context
