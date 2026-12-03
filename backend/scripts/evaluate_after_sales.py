"""固定中文售后集：真实混合检索消融与有限回答检查；仅写随机Milvus库。"""

import argparse
import asyncio
import hashlib
import json
import re
import statistics
from pathlib import Path
from time import perf_counter
from uuid import NAMESPACE_URL, uuid4, uuid5

from langchain_core.embeddings import Embeddings
from pymilvus import Function, FunctionType, MilvusClient

from app.core.config import get_settings
from app.modules.rag import vector_store
from app.modules.rag.chunker import split_parent_child_document
from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings
from app.modules.rag.grounding import encode_sources
from app.modules.rag.schemas import ParsedBlock, ParsedDocument

DATA = Path(__file__).resolve().parents[1] / "evals/after-sales-v1.json"


def validate_dataset(data):
    """执行前校验标注与范围；自动校验不能代替人工审核答案。"""
    documents, cases = data["documents"], data["cases"]
    if not data.get("version") or not documents or not cases:
        raise ValueError("数据集版本、资料和问题不能为空")
    document_ids = [d["id"] for d in documents]
    if len(set(document_ids)) != len(document_ids):
        raise ValueError("资料编号重复")
    allowed = {d["id"] for d in documents if d["published"] and d["workspace"] == "allowed"}
    for field in ("id", "query"):
        values = [c[field] for c in cases]
        if len(set(values)) != len(values) or any(not value.strip() for value in values):
            raise ValueError(f"问题{field}重复或为空")
    for case in cases:
        if case["split"] not in {"dev", "holdout"} or type(case["answerable"]) is not bool:
            raise ValueError("问题分组或可回答标签无效")
        if not set(case["relevant"]) <= allowed:
            raise ValueError("问题标注包含越权或失效资料")
        if case["answerable"] and not case["relevant"]:
            raise ValueError("可回答问题必须标注资料来源")
        if case.get("expected_behavior", "answer") not in {"answer", "clarify", "abstain"}:
            raise ValueError("回答行为标签无效")
        for role, content in case.get("history", []):
            if role not in {"human", "ai"} or not isinstance(content, str) or not content.strip():
                raise ValueError("多轮历史必须是非空human/ai消息")
        for fact in case.get("expected_facts", []):
            if not fact["text"].strip() or not set(fact["source_ids"]) <= allowed:
                raise ValueError("待复核事实的正文或资料来源无效")
    return {
        "version": data["version"],
        "documents": len(documents),
        "cases": len(cases),
        "dev": sum(c["split"] == "dev" for c in cases),
        "holdout": sum(c["split"] == "holdout" for c in cases),
        "multi_turn": sum(bool(c.get("history")) for c in cases),
        "independent_human_review": "pending",
    }


def answer_metrics(answer, *, status, finish_reason, source_count, required_terms):
    """区分请求、结束原因和内容质量，语义支持度保留人工审核。"""
    complete = False if status != "completed" or not answer.strip() else None
    if status == "completed" and answer.strip() and finish_reason == "stop":
        complete = True
    if finish_reason in {"length", "max_tokens", "content_filter"}:
        complete = False
    return {
        "generation_complete": complete,
        "truncated": finish_reason in {"length", "max_tokens"},
        "citation_check": citation_metrics(answer, source_count),
        "term_coverage_proxy": sum(t in answer for t in required_terms) / len(required_terms)
        if required_terms
        else None,
        "semantic_support": None,
        "human_review_status": "pending",
        "needs_human_review": True,
    }


def prepare_answer_cases(retrieval, data, dataset_sha256, *, allow_fulltext_proxy=False):
    """在任何外部调用前检查报告身份；默认拒绝全文替代实际检索片段。"""
    validate_dataset(data)
    if retrieval.get("dataset") != data["version"] or retrieval.get("dataset_sha256") != dataset_sha256:
        raise ValueError("检索报告与数据集版本或SHA256不一致，请重新运行检索")
    profiles = [p for p in retrieval["profiles"] if p["name"] == retrieval["selected_on_dev"]]
    if len(profiles) != 1:
        raise ValueError("开发集选定配置不存在或重复")
    cases = {c["id"]: c for c in data["cases"]}
    documents = {d["id"]: d for d in data["documents"] if d["published"] and d["workspace"] == "allowed"}
    legacy_ids = {"holdout-00", "holdout-02", "holdout-10", "holdout-13", "negative-0", "negative-1"}
    has_selection = any("evaluate_answer" in c for c in cases.values())
    selected = {c["id"] for c in cases.values() if c.get("evaluate_answer")} if has_selection else legacy_ids
    rows = [r for r in profiles[0]["rows"] if r["id"] in selected]
    if not rows or len(rows) > 6 or len({r["id"] for r in rows}) != len(rows) or {r["id"] for r in rows} != selected:
        raise ValueError("回答样本必须完整且不重复，数量为1至6个")
    prepared = []
    for row in rows:
        case = cases[row["id"]]
        if row["query"] != case["query"] or not set(row["found"]) <= documents.keys():
            raise ValueError("检索问题或候选资料与数据集不一致")
        context = row.get("retrieved_context")
        scope = "retrieved_parent_chunks"
        if context is None and allow_fulltext_proxy:
            context = encode_sources(
                [{"number": i, "content": documents[d]["text"]} for i, d in enumerate(dict.fromkeys(row["found"]), 1)]
            )
            scope = "document_fulltext_proxy"
        if not isinstance(context, str):
            raise ValueError("缺少实际检索片段，默认拒绝用文档全文代替")
        try:
            structured = json.loads(context)
        except ValueError:
            structured = None
        source_count = (
            len(structured["sources"])
            if isinstance(structured, dict) and isinstance(structured.get("sources"), list)
            else len(re.findall(r"(?m)^\[\d+\]", context))
        )
        prepared.append(dict(case, context=context, context_scope=scope, source_count=source_count))
    return prepared


class CachedEmbeddings(Embeddings):
    """仅实验进程缓存同文向量，减少重复付费与网络噪声。"""

    def __init__(self, source):
        self.source, self.cache = source, {}

    def embed_documents(self, texts):
        missing = list(dict.fromkeys(text for text in texts if text not in self.cache))
        if missing:
            self.cache.update(zip(missing, self.source.embed_documents(missing), strict=True))
        return [self.cache[text] for text in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def retrieval_metrics(found, relevant, k=3):
    """文档级Recall@K/MRR，去重后计算，不拿无答案样本稀释分母。"""
    ranked = list(dict.fromkeys(found))[:k]
    hits = set(ranked) & set(relevant)
    rank = next((i for i, item in enumerate(ranked, 1) if item in relevant), None)
    return {"recall": len(hits) / len(set(relevant)) if relevant else None, "mrr": 1 / rank if rank else 0}


def citation_metrics(answer, source_count):
    """只检查数字引用是否存在，不冒充语义支持度评分。"""
    ids = [int(value) for value in re.findall(r"\[(\d+)\]", answer)]
    invalid = sorted({i for i in ids if i < 1 or i > source_count})
    return {
        "citation_count": len(ids),
        "invalid_citations": invalid,
        "citation_indices_valid": not invalid,
        "has_citations": bool(ids),
    }


def summarize(rows, split):
    """延迟包含缓存后的查询向量处理及真实Milvus访问，不作为冷启动指标。"""
    selected = [r for r in rows if r["split"] == split and r["relevant"]]
    return {
        "count": len(selected),
        "recall_at_3": statistics.mean(r["recall"] for r in selected) if selected else None,
        "mrr_at_3": statistics.mean(r["mrr"] for r in selected) if selected else None,
        "p95_ms": sorted(r["ms"] for r in selected)[max(0, int(len(selected) * 0.95 + 0.999) - 1)]
        if selected
        else None,
    }


def main():
    """真实依赖必须显式启动；本地测试集不含客户私有资料。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--answers", action="store_true", help="额外调用最多6次真实回答")
    parser.add_argument("--dataset", type=Path, default=DATA)
    parser.add_argument("--validate-only", action="store_true", help="仅离线校验数据集，不连接任何服务")
    args = parser.parse_args()
    data = json.loads(args.dataset.read_text(encoding="utf-8"))
    validation = validate_dataset(data)
    if args.validate_only:
        print(json.dumps(validation, ensure_ascii=False))
        return
    if not args.run:
        parser.error("实际实验需 --run；回答评估另加 --answers")
    settings = get_settings()
    original_db = settings.milvus_database
    database = "eval_" + uuid4().hex
    client = MilvusClient(uri=str(settings.milvus_uri), token=settings.milvus_token.get_secret_value())
    output = DATA.parent / "results" / database
    output.mkdir(parents=True)
    report = {
        "dataset_sha256": hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        "dataset": data["version"],
        "scope": "fixed original/demo Chinese corpus; cached embeddings; real Milvus",
        "profiles": [],
        "label_review": validation["independent_human_review"],
        "retrieval_history_policy": "raw_question_only_no_rewrite",
    }
    created = False
    try:
        client.create_database(database)
        created = True
        settings.milvus_database = database
        embeddings = CachedEmbeddings(
            create_bailian_embeddings() if settings.embedding_provider == "bailian" else create_ollama_embeddings()
        )
        # 一次预热所有问题，避免只让后测配置获益；切片成本另记。
        embeddings.embed_documents([c["query"] for c in data["cases"]])
        profiles = [
            ("baseline", 3000, 1000, 150, 1, 60),
            ("small-diverse", 1200, 400, 80, 3, 60),
            ("small-rrf20", 1200, 400, 80, 3, 20),
        ]
        contexts = {}
        workspace, kb = uuid4(), uuid4()
        for name, parent_size, child_size, overlap, fetch, rrf in profiles:
            store = vector_store.create_vector_store(embeddings, "evaluation_" + name.replace("-", "_"))
            parent_map, allowed_versions = {}, []
            started = perf_counter()
            try:
                for doc in data["documents"]:
                    version = uuid5(NAMESPACE_URL, data["version"] + doc["id"])
                    parents, children = split_parent_child_document(
                        ParsedDocument(parser_version="evaluation-v1", blocks=[ParsedBlock(text=doc["text"])]),
                        content_format="text",
                        parent_chunk_size=parent_size,
                        chunk_size=child_size,
                        chunk_overlap=overlap,
                        version_id=version,
                    )
                    allowed = doc["workspace"] == "allowed" and doc["published"]
                    if allowed:
                        allowed_versions.append(version)
                        parent_map.update({p.metadata["parent_id"]: (doc["id"], p.page_content) for p in parents})
                    vector_store.add_document_chunks(
                        store,
                        children,
                        workspace_id=workspace,
                        knowledge_base_id=kb,
                        document_id=version,
                        version_id=version,
                    )
                index_seconds = perf_counter() - started
                rows = []
                ranker = Function(
                    name="rrf",
                    input_field_names=[],
                    function_type=FunctionType.RERANK,
                    params={"reranker": "rrf", "k": rrf},
                )
                for case in data["cases"]:
                    started = perf_counter()
                    expr = (
                        f'workspace_id == "{workspace}" and knowledge_base_id == "{kb}" and version_id in '
                        + json.dumps([str(v) for v in allowed_versions])
                    )
                    children = store.similarity_search(
                        case["query"],
                        k=3 * fetch,
                        fetch_k=3 * fetch,
                        expr=expr,
                        reranker=ranker,
                        timeout=settings.milvus_timeout_seconds,
                    )
                    parents = list(dict.fromkeys(str(c.metadata.get("parent_id")) for c in children))[:3]
                    assert all(p in parent_map for p in parents), "检索越过版本/权限候选边界"
                    found = [parent_map[p][0] for p in parents]
                    rows.append(
                        dict(
                            case,
                            found=found,
                            retrieval_query=case["query"],
                            retrieval_used_history=False,
                            ms=round((perf_counter() - started) * 1000, 2),
                            **retrieval_metrics(found, case["relevant"]),
                        )
                    )
                    contexts[name, case["id"]] = (
                        encode_sources([{"number": i, "content": parent_map[p][1]} for i, p in enumerate(parents, 1)])
                        if parents
                        else ""
                    )
                for row in rows:
                    row["retrieved_context"] = contexts[name, row["id"]]
                profile = {
                    "name": name,
                    "parent_size": parent_size,
                    "child_size": child_size,
                    "overlap": overlap,
                    "fetch_multiplier": fetch,
                    "rrf_k": rrf,
                    "index_seconds": round(index_seconds, 2),
                    "rows": rows,
                    "dev": summarize(rows, "dev"),
                    "holdout": summarize(rows, "holdout"),
                }
                report["profiles"].append(profile)
                print(json.dumps({"profile": name, "dev": profile["dev"], "holdout": profile["holdout"]}), flush=True)
            finally:
                store.client.close()
        # 只按开发集选择；相同指标优先基线，保留集不参与调参。
        chosen = max(report["profiles"], key=lambda p: (p["dev"]["recall_at_3"], p["dev"]["mrr_at_3"]))
        report["selected_on_dev"] = chosen["name"]
        report["answers"] = []
        report["completed"] = True
    finally:
        settings.milvus_database = original_db
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if created:
            client.use_database(database)
            for collection in client.list_collections():
                client.drop_collection(collection)
            client.use_database("default")
            client.drop_database(database)
        client.close()
    print(json.dumps({"retrieval_report": str(output / "result.json")}), flush=True)
    if args.answers:
        from scripts.benchmark_models import benchmark

        asyncio.run(benchmark(output / "result.json", dataset_path=args.dataset, answers_only=True))


if __name__ == "__main__":
    main()
