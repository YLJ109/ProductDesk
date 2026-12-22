"""固定中文售后集：真实混合检索消融与有限回答检查；仅写随机Milvus库。"""

import asyncio
import json
from pathlib import Path
from time import perf_counter
from uuid import NAMESPACE_URL, uuid4, uuid5

from pymilvus import Function, FunctionType, MilvusClient

from app.core.config import get_settings
from app.modules.conversations.budget import CallBudget, reported_cost
from app.modules.conversations.usage import ModelUsageRecorder
from app.modules.platform.model_config import current_model, load_runtime_model
from app.modules.rag import vector_store
from app.modules.rag.answer import ANSWER_PROMPT, EMPTY_ANSWER, create_chat_model, model_runtime_scope
from app.modules.rag.chunker import split_parent_child_document
from app.modules.rag.embeddings import create_bailian_embeddings
from app.modules.rag.grounding import UNVERIFIED_ANSWER, encode_sources, paragraph_context, restore_selection
from app.modules.rag.schemas import ParsedBlock, ParsedDocument
from scripts.evaluate_after_sales import validate_dataset


async def main():
    data = json.loads(Path("evals/after-sales-v6.json").read_text("utf8"))
    validate_dataset(data)
    runtime = load_runtime_model()
    assert runtime.provider == "bailian" and runtime.connection.model == "qwen-plus"
    settings = get_settings()
    budget = CallBudget(1000000, prices=None, max_cost=None)
    report = {"samples": []}
    prices = None
    output = Path("test-artifacts/live-v6") / uuid4().hex
    output.mkdir(parents=True)
    print(output, flush=True)

    async def request(name, question, context, concurrency, *, history=None, output_limit=256):
        started = perf_counter()
        recorder = ModelUsageRecorder(
            runtime.provider, runtime.connection.model, budget=budget, max_output_tokens=output_limit
        )
        result = {
            "id": name,
            "concurrency": concurrency,
            "first_text_ms": None,
            "status": "failed",
            "finish_reason": None,
            "max_output_tokens": output_limit,
        }
        chunks = []
        token = current_model.set(runtime)
        try:
            async with model_runtime_scope(), asyncio.timeout(45):
                if not context.strip():
                    chunks.append(EMPTY_ANSWER)
                    result["finish_reason"] = "local_no_context"
                else:
                    model = create_chat_model().bind(max_tokens=output_limit)
                    prompt = ANSWER_PROMPT.invoke(
                        {"question": question, "context": paragraph_context(context), "history": history or []}
                    ).to_messages()
                    async for part in model.astream(prompt, config={"callbacks": [recorder]}):
                        if part.response_metadata.get("finish_reason"):
                            result["finish_reason"] = part.response_metadata["finish_reason"]
                        if part.text:
                            if result["first_text_ms"] is None:
                                result["first_text_ms"] = round((perf_counter() - started) * 1000, 2)
                            chunks.append(part.text)
                result.update(status="completed", answer="".join(chunks))
        except Exception as exc:
            result["error_type"] = type(exc).__name__  # 不记录异常文本/URL/凭据。
        finally:
            result["raw_answer"] = "".join(chunks)
            result["answer"] = restore_selection(result["raw_answer"], context) if context.strip() else EMPTY_ANSWER
            result["grounding_accepted"] = bool(context.strip()) and result["answer"] != UNVERIFIED_ANSWER
            current_model.reset(token)
            records = recorder.finish()
            result["total_ms"] = round((perf_counter() - started) * 1000, 2)
            result["usage"] = [r.model_dump(mode="json") for r in records]
            costs = [reported_cost(r.input_tokens, r.output_tokens, prices) for r in records]
            result["reported_cost"] = str(sum(costs)) if costs and all(c is not None for c in costs) else None
            report["samples"].append(result)

        return result

    database = "eval_" + uuid4().hex
    original_db = settings.milvus_database
    client = MilvusClient(uri=str(settings.milvus_uri), token=settings.milvus_token.get_secret_value())
    created = False
    try:
        client.create_database(database)
        created = True
        settings.milvus_database = database
        embeddings = create_bailian_embeddings()
        profiles = [("baseline", 3000, 1000, 150, 1, 60)]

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

                ranker = Function(
                    name="rrf",
                    input_field_names=[],
                    function_type=FunctionType.RERANK,
                    params={"reranker": "rrf", "k": rrf},
                )
                for case in data["cases"]:
                    if case["split"] != "holdout":
                        continue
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

                    context = (
                        encode_sources([{"number": i, "content": parent_map[p][1]} for i, p in enumerate(parents, 1)])
                        if parents
                        else ""
                    )
                    retrieval = (perf_counter() - started) * 1000
                    if len(context.encode()) > 14000:
                        raise ValueError("oversize")
                    r = await request(
                        case["id"],
                        case["query"],
                        context,
                        1,
                        history=[tuple(item) for item in case.get("history", [])],
                        output_limit=512,
                    )
                    r.update(
                        ms=round((perf_counter() - started) * 1000, 2),
                        retrieval=round(retrieval, 2),
                        found=found,
                        answerable=case["answerable"],
                        relevant=case["relevant"],
                    )
                    (output / "result.json").write_text(json.dumps(report, ensure_ascii=False), "utf8")
                    print(len(report["samples"]), r["status"], r.get("error_type"), r["ms"], flush=True)
                    if r["status"] != "completed" or not r["usage"]:
                        break
            finally:
                store.client.close()
    finally:
        settings.milvus_database = original_db
        if created:
            client.use_database(database)
            for collection in client.list_collections():
                client.drop_collection(collection)
            client.use_database("default")
            client.drop_database(database)
        client.close()


if __name__ == "__main__":
    import sys

    if sys.argv[1:] != ["--run"]:
        raise SystemExit("付费模型和向量请求，确认后传 --run")
    asyncio.run(main())
