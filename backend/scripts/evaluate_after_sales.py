"""固定中文售后集：真实混合检索消融与有限回答检查；仅写随机Milvus库。"""

import argparse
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
from app.modules.rag.answer import generate_answer
from app.modules.rag.chunker import split_parent_child_document
from app.modules.rag.embeddings import create_bailian_embeddings, create_ollama_embeddings
from app.modules.rag.schemas import ParsedBlock, ParsedDocument

DATA = Path(__file__).resolve().parents[1] / "evals/after-sales-v1.json"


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
        "recall_at_3": statistics.mean(r["recall"] for r in selected),
        "mrr_at_3": statistics.mean(r["mrr"] for r in selected),
        "p95_ms": sorted(r["ms"] for r in selected)[max(0, int(len(selected) * 0.95 + 0.999) - 1)],
    }


def main():
    """真实依赖必须显式启动；本地测试集不含客户私有资料。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--answers", action="store_true", help="额外调用最多6次真实回答")
    args = parser.parse_args()
    if not args.run:
        parser.error("实际实验需 --run；回答评估另加 --answers")
    data = json.loads(DATA.read_text(encoding="utf-8"))
    settings = get_settings()
    original_db = settings.milvus_database
    database = "eval_" + uuid4().hex
    client = MilvusClient(uri=str(settings.milvus_uri), token=settings.milvus_token.get_secret_value())
    output = DATA.parent / "results" / database
    output.mkdir(parents=True)
    report = {
        "dataset_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "dataset": data["version"],
        "scope": "fixed original/demo Chinese corpus; cached embeddings; real Milvus",
        "profiles": [],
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
                            ms=round((perf_counter() - started) * 1000, 2),
                            **retrieval_metrics(found, case["relevant"]),
                        )
                    )
                    contexts[name, case["id"]] = "\n\n".join(
                        f"[{i}] {parent_map[p][1]}" for i, p in enumerate(parents, 1)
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
        if args.answers:
            cases = [
                c
                for c in data["cases"]
                if c["id"] in ("holdout-00", "holdout-02", "holdout-10", "holdout-13", "negative-0", "negative-1")
            ]
            for case in cases:
                started = perf_counter()
                try:
                    answer = generate_answer(case["query"], contexts[chosen["name"], case["id"]])
                except Exception as exc:
                    report["answers"].append(
                        {
                            "id": case["id"],
                            "status": "failed",
                            "error_type": type(exc).__name__,
                            "seconds": round(perf_counter() - started, 2),
                        }
                    )
                    continue
                terms = case["required_terms"]
                report["answers"].append(
                    {
                        "id": case["id"],
                        "question": case["query"],
                        "answer": answer,
                        "status": "completed",
                        "citation_check": citation_metrics(
                            answer, len(re.findall(r"(?m)^\[\d+\]", contexts[chosen["name"], case["id"]]))
                        ),
                        "required_terms": terms,
                        "term_coverage_proxy": sum(t in answer for t in terms) / len(terms),
                        "answerable": case["answerable"],
                        "seconds": round(perf_counter() - started, 2),
                        "needs_human_review": True,
                    }
                )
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


if __name__ == "__main__":
    main()
