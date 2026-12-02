"""显式最小云端/本地模型流式、工具调用与用量探测，不发送业务资料。"""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import SecretStr

from app.core.config import get_settings
from app.core.prompts import get_prompt
from app.modules.conversations.usage import ModelUsageRecorder
from app.modules.platform.model_config import RuntimeModel, current_model
from app.modules.platform.schemas import ModelConnection
from app.modules.rag.answer import create_chat_model, model_runtime_scope


async def probe(provider: str) -> dict:
    """使用环境中的实际连接；仅测试快照，不改变数据库默认连接。"""
    settings = get_settings()
    cloud = provider == "bailian"
    runtime = RuntimeModel(
        provider,
        ModelConnection(
            base_url=str(settings.llm_api_base) if cloud else str(settings.ollama_api_base),
            model=settings.llm_model if cloud else settings.ollama_model,
            timeout_seconds=30 if cloud else 120,
            max_tokens=128,
            stream_usage=True,
        ),
        settings.llm_api_key if cloud else SecretStr(settings.ollama_api_key.get_secret_value() or "ollama"),
        0,
        "database",
    )
    recorder = ModelUsageRecorder(provider, runtime.connection.model)
    started = perf_counter()
    result = {
        "provider": provider,
        "model": runtime.connection.model,
        "stream_text": False,
        "tool_call": False,
        "tool_result_reply": False,
        "error_type": None,
    }
    token = current_model.set(runtime)
    try:
        async with asyncio.timeout(45 if cloud else 150), model_runtime_scope():
            model = create_chat_model()
            text = ""
            async for chunk in model.astream(get_prompt("model_probe"), config={"callbacks": [recorder]}):
                text += chunk.text
            result["stream_text"] = bool(text.strip())

            @tool(description="Return a fixed connectivity check result. No business side effects.")
            def diagnostic_ping() -> str:
                return "ok"

            messages = [HumanMessage(content=get_prompt("model_tool_probe"))]
            response = await model.bind_tools([diagnostic_ping]).ainvoke(messages, config={"callbacks": [recorder]})
            result["tool_call"] = any(call["name"] == "diagnostic_ping" for call in response.tool_calls)
            if result["tool_call"]:
                calls = [ToolMessage(content="ok", tool_call_id=call["id"]) for call in response.tool_calls]
                final = await model.ainvoke([*messages, response, *calls], config={"callbacks": [recorder]})
                result["tool_result_reply"] = bool(final.text.strip())
    except Exception as exc:
        result["error_type"] = type(exc).__name__
    finally:
        current_model.reset(token)
    result["calls"] = [row.model_dump(mode="json") for row in recorder.finish()]
    result["duration_ms"] = round((perf_counter() - started) * 1000)
    return result


def main():
    """仅 --live 调用；结果无密钥、URL、模型原文或业务正文。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--provider", choices=["bailian", "ollama"], required=True)
    args = parser.parse_args()
    if not args.live:
        parser.exit(message="未调用模型；显式 --live 才执行。\n")
    result = asyncio.run(probe(args.provider))
    output = Path("test-artifacts/model-configuration")
    output.mkdir(parents=True, exist_ok=True)
    (output / f"real-{args.provider}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False))
    if result["error_type"] or not all(result[key] for key in ("stream_text", "tool_call", "tool_result_reply")):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
