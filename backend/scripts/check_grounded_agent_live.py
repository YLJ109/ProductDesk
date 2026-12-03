"""真实模型与Agent图、真实工具封装；公开演示检索替身，不访问业务数据库。"""

import argparse
import asyncio
import json
from contextlib import aclosing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.modules.agent import tools
from app.modules.agent.service import stream_agent
from app.modules.conversations.budget import CallBudget
from app.modules.conversations.usage import ModelUsageRecorder
from app.modules.platform.model_config import load_runtime_model


async def check():
    """最多90秒；保留失败与用量，不自动重试或操作售后业务。"""
    runtime = load_runtime_model()
    usage = ModelUsageRecorder(
        runtime.provider, runtime.connection.model, budget=CallBudget(200000), max_output_tokens=2048
    )
    source = dict(
        id=uuid4(),
        version_id=uuid4(),
        title="公开演示卡纸分类",
        content="看不清卡纸位置或无法取出时，应停止自行操作并转技术支持。",
    )
    output = Path("evals/results") / ("agent_grounding_" + uuid4().hex)
    output.mkdir(parents=True)
    report = {
        "scope": "real model + graph + tool wrapper; simulated public retrieval, not DB/HTTP/RBAC/ticket acceptance",
        "completed": False,
    }
    events = []
    try:
        with (
            patch.object(tools, "SessionLocal"),
            patch.object(tools.retrieval_service, "search_parent_chunks", return_value=[source]) as retrieval,
        ):
            async with (
                asyncio.timeout(90),
                aclosing(
                    stream_agent(
                        "请查询知识库：看不清卡纸位置或无法取出时，资料要求怎么办？只依据原文回答。",
                        workspace_id=uuid4(),
                        user_id=uuid4(),
                        knowledge_base_id=uuid4(),
                        usage_callback=usage,
                    )
                ) as stream,
            ):
                async for event in stream:
                    events.append(event)
            report["retrieval_calls"] = retrieval.call_count
        text = "".join(data["text"] for name, data in events if name == "delta")
        report.update(answer=text, events=events)
        assert report["retrieval_calls"] >= 1, "未调用资料工具"
        assert source["content"] in text and '"excerpts"' not in text and "本次资料原文" in text, "未输出核验后的摘录"
        assert any(name == "sources" for name, _ in events), "未返回来源"
        report["completed"] = True
    except Exception as exc:
        report["error_type"] = type(exc).__name__
    finally:
        report["usage"] = [r.model_dump(mode="json") for r in usage.finish()]
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"report": str(output / "result.json"), "completed": report["completed"]}))
    if not report["completed"]:
        raise SystemExit(1)


def main():
    """外部模型调用必须显式开启。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="store_true")
    if not parser.parse_args().run:
        parser.error("真实模型调用需要 --run")
    asyncio.run(check())


if __name__ == "__main__":
    main()
