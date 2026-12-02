"""显式运行一次最小供应商探测，不发送项目或用户业务资料。"""

import argparse
import asyncio
import json
from pathlib import Path

from app.core.config import get_settings
from app.modules.conversations.usage import ModelUsageRecorder
from app.modules.rag.answer import create_chat_model


async def probe() -> dict:
    """固定提示，八个输出 token，三十秒总上限，无重试。"""
    settings = get_settings()
    model_name = settings.ollama_model if settings.llm_provider == "ollama" else settings.llm_model
    recorder = ModelUsageRecorder(settings.llm_provider, model_name)
    chunks = 0
    error_type = None
    try:
        async with asyncio.timeout(30):
            model = create_chat_model().bind(stream_usage=True, max_tokens=8)
            async for _ in model.astream("只回复：好", config={"callbacks": [recorder]}):
                chunks += 1
    except Exception as exc:
        error_type = type(exc).__name__  # 不输出供应商异常原文，避免泄露地址或请求内容。
    records = recorder.finish()
    return {
        "provider": settings.llm_provider,
        "model": model_name,
        "requested_stream_usage": True,
        "output_token_limit": 8,
        "received_chunks": chunks,
        "error_type": error_type,
        "usage_reported": any(row.total_tokens is not None for row in records),
        "calls": [row.model_dump(mode="json") for row in records],
    }


def main():
    """只有明确 --live 才调用真实服务；结果仅保存安全元信息。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="实际调用当前配置模型一次")
    parser.add_argument("--output", type=Path, help="可选的本地 JSON 证据路径")
    args = parser.parse_args()
    if not args.live:
        parser.exit(message="未调用供应商。使用 --live 显式运行一次最多 8 输出 token 的探测。\n")
    result = asyncio.run(probe())
    content = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content + "\n", encoding="utf-8")
    print(content)
    if result["error_type"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
