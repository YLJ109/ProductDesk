"""有限模型并发与回答质量实验；记录失败，不重试或调整系统代理。"""

import argparse
import asyncio
import hashlib
import json
import math
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from app.core.config import get_settings
from app.modules.conversations.budget import CallBudget, reported_cost
from app.modules.conversations.usage import ModelUsageRecorder
from app.modules.platform.model_config import current_model, load_runtime_model
from app.modules.rag.answer import ANSWER_PROMPT, EMPTY_ANSWER, create_chat_model, model_runtime_scope
from app.modules.rag.grounding import UNVERIFIED_ANSWER, paragraph_context, restore_selection
from scripts.evaluate_after_sales import DATA, answer_metrics, prepare_answer_cases


async def benchmark(
    report_path=None, *, dataset_path=DATA, answers_only=False, allow_fulltext_proxy=False, answer_max_tokens=1024
):
    """最多12个压测请求和6个回答样本，各请求45秒上限。"""
    if not 128 <= answer_max_tokens <= 4096:
        raise ValueError("回答输出上限必须在128至4096之间")
    if answers_only and not report_path:
        raise ValueError("只评估回答时必须指定检索报告")
    answer_cases = []
    dataset_hash = None
    if report_path:
        dataset_path = Path(dataset_path)
        dataset_hash = hashlib.sha256(dataset_path.read_bytes()).hexdigest()
        answer_cases = prepare_answer_cases(
            json.loads(Path(report_path).read_text(encoding="utf-8")),
            json.loads(dataset_path.read_text(encoding="utf-8")),
            dataset_hash,
            allow_fulltext_proxy=allow_fulltext_proxy,
        )
    settings = get_settings()
    runtime = load_runtime_model()
    prices = settings.model_token_prices.get(f"{runtime.provider}/{runtime.connection.model}")
    output = Path("evals/results") / ("model_" + uuid4().hex)
    output.mkdir(parents=True)
    report = {
        "model": runtime.connection.model,
        "provider": runtime.provider,
        "load_max_output_tokens": 256,
        "answer_max_output_tokens": answer_max_tokens,
        "timeout_seconds": 45,
        "prices_per_million": prices,
        "samples": [],
        "concurrency": [],
        "dataset_sha256": dataset_hash,
        "answers_only": answers_only,
        "completed": False,
        "human_review_status": "pending",
    }
    budget = CallBudget(200000, prices=prices, max_cost=settings.model_turn_max_cost)

    def save():
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    def model_context(context):
        # 旧版报告的 [1] 纯文本只用于重放，不能作为结构化来源通过校验。
        try:
            return paragraph_context(context)
        except json.JSONDecodeError:
            return context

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
                        {"question": question, "context": model_context(context), "history": history or []}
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
            save()
        return result

    for concurrency in () if answers_only else (1, 2, 4):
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
    if answer_cases:
        for case in answer_cases:
            result = await request(
                case["id"],
                case["query"],
                case["context"],
                1,
                history=[tuple(item) for item in case.get("history", [])],
                output_limit=answer_max_tokens,
            )
            answer = result.get("answer", "")
            result.update(
                context_scope=case["context_scope"],
                retrieved_context=case["context"],
                source_count=case["source_count"],
                question=case["query"],
                history=case.get("history", []),
                answerable=case["answerable"],
                required_terms=case["required_terms"],
                expected_facts=case.get("expected_facts", []),
                expected_behavior=case.get("expected_behavior"),
                **answer_metrics(
                    answer,
                    status=result["status"],
                    finish_reason=result["finish_reason"],
                    source_count=case["source_count"],
                    required_terms=case["required_terms"],
                ),
            )
            save()
    report["reserved_units"] = budget.units
    report["reserved_cost"] = str(budget.reserved_cost) if prices else None
    report["completed"] = True
    save()
    print(json.dumps({"model_report": str(output / "result.json"), "samples": len(report["samples"])}), flush=True)
    return report


def main():
    """真实外部调用需显式 --run。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--retrieval-report", type=Path)
    parser.add_argument("--dataset", type=Path, default=DATA)
    parser.add_argument("--answers-only", action="store_true", help="仅运行最多6个回答，不做并发压测")
    parser.add_argument(
        "--allow-fulltext-proxy", action="store_true", help="显式允许旧报告全文代理，不作为真实片段评测"
    )
    parser.add_argument("--answer-max-tokens", type=int, default=1024)
    args = parser.parse_args()
    if not args.run:
        parser.error("使用 --run 开始有限真实模型实验")
    asyncio.run(
        benchmark(
            args.retrieval_report,
            dataset_path=args.dataset,
            answers_only=args.answers_only,
            allow_fulltext_proxy=args.allow_fulltext_proxy,
            answer_max_tokens=args.answer_max_tokens,
        )
    )


if __name__ == "__main__":
    main()
