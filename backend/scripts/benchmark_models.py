"""有限模型并发与回答质量实验；记录失败，不重试或调整系统代理。"""

import argparse
import asyncio
import json
import math
import re
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from app.core.config import get_settings
from app.modules.conversations.budget import CallBudget, reported_cost
from app.modules.conversations.usage import ModelUsageRecorder
from app.modules.platform.model_config import current_model, load_runtime_model
from app.modules.rag.answer import ANSWER_PROMPT, create_chat_model, model_runtime_scope
from scripts.evaluate_after_sales import citation_metrics


async def benchmark(report_path=None):
    """最多12个压测请求和6个回答样本，各请求45秒上限。"""
    settings = get_settings()
    runtime = load_runtime_model()
    prices = settings.model_token_prices.get(f"{runtime.provider}/{runtime.connection.model}")
    output = Path("evals/results") / ("model_" + uuid4().hex)
    output.mkdir(parents=True)
    report = {
        "model": runtime.connection.model,
        "provider": runtime.provider,
        "max_output_tokens": 256,
        "timeout_seconds": 45,
        "prices_per_million": prices,
        "samples": [],
        "concurrency": [],
    }
    budget = CallBudget(200000, prices=prices, max_cost=settings.model_turn_max_cost)

    def save():
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    async def request(name, question, context, concurrency):
        started = perf_counter()
        recorder = ModelUsageRecorder(runtime.provider, runtime.connection.model, budget=budget, max_output_tokens=256)
        result = {"id": name, "concurrency": concurrency, "first_text_ms": None, "status": "failed"}
        token = current_model.set(runtime)
        try:
            async with model_runtime_scope(), asyncio.timeout(45):
                model = create_chat_model().bind(max_tokens=256)
                prompt = ANSWER_PROMPT.invoke({"question": question, "context": context}).to_messages()
                chunks = []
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
            current_model.reset(token)
            records = recorder.finish()
            result["total_ms"] = round((perf_counter() - started) * 1000, 2)
            result["usage"] = [r.model_dump(mode="json") for r in records]
            costs = [reported_cost(r.input_tokens, r.output_tokens, prices) for r in records]
            result["reported_cost"] = str(sum(costs)) if costs and all(c is not None for c in costs) else None
            report["samples"].append(result)
            save()
        return result

    for concurrency in (1, 2, 4):
        semaphore = asyncio.Semaphore(concurrency)

        async def limited(i):
            async with semaphore:
                return await request(
                    f"load-{concurrency}-{i}",
                    "打印机反复卡纸应该怎么办？请简短回答。",
                    "[1] 售后演练规范\n请断电后按手册清理卡纸，反复发生时记录型号和现象，交技术支持处理。",
                    concurrency,
                )

        started = perf_counter()
        rows = await asyncio.gather(*(limited(i) for i in range(4)))
        success = [r for r in rows if r["status"] == "completed"]
        durations = sorted(r["total_ms"] for r in rows)
        summary = {
            "concurrency": concurrency,
            "samples": 4,
            "completed": len(success),
            "p50_ms": (durations[1] + durations[2]) / 2,
            "p95_ms": durations[math.ceil(len(rows) * 0.95) - 1],
            "elapsed_seconds": round(perf_counter() - started, 2),
        }
        report["concurrency"].append(summary)
        save()
        print(json.dumps(summary), flush=True)
    if report_path:
        retrieval = json.loads(Path(report_path).read_text(encoding="utf-8"))
        data = json.loads(Path("evals/after-sales-v1.json").read_text(encoding="utf-8"))
        documents = {d["id"]: d for d in data["documents"]}
        profile = next(p for p in retrieval["profiles"] if p["name"] == retrieval["selected_on_dev"])
        cases = [
            c
            for c in profile["rows"]
            if c["id"] in ("holdout-00", "holdout-02", "holdout-10", "holdout-13", "negative-0", "negative-1")
        ]
        for case in cases:
            context = "\n\n".join(
                f"[{i}] {documents[d]['text']}" for i, d in enumerate(dict.fromkeys(case["found"]), 1)
            )
            scope = "retrieved_parent_chunks" if "retrieved_context" in case else "document_fulltext_proxy"
            context = case.get("retrieved_context", context)
            result = await request(case["id"], case["query"], context, 1)
            answer = result.get("answer", "")
            result.update(
                context_scope=scope,
                citation_check=citation_metrics(answer, len(re.findall(r"(?m)^\[\d+\]", context))),
                question=case["query"],
                answerable=case["answerable"],
                required_terms=case["required_terms"],
                term_coverage_proxy=sum(t in answer for t in case["required_terms"]) / len(case["required_terms"]),
            )
            save()
    report["reserved_units"] = budget.units
    report["reserved_cost"] = str(budget.reserved_cost) if prices else None
    report["completed"] = True
    save()


def main():
    """真实外部调用需显式 --run。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--retrieval-report", type=Path)
    args = parser.parse_args()
    if not args.run:
        parser.error("使用 --run 开始有限真实模型实验")
    asyncio.run(benchmark(args.retrieval_report))


if __name__ == "__main__":
    main()
