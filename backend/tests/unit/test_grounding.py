"""对照原文的硬校验，覆盖否定条件、错引用和未校验流泄露。"""

import asyncio
import json
from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessageChunk
from langchain_core.runnables import RunnableLambda

from app.modules.rag import answer
from app.modules.rag.grounding import UNVERIFIED_ANSWER, encode_sources, render_agent_selection, render_grounded_answer
from scripts.evaluate_after_sales import citation_metrics

CONTEXT = encode_sources(
    [
        {"number": 1, "title": "卡纸规范", "content": "看不清位置时停止操作，不要自行拆卸。"},
        {"number": 2, "title": "其他规范", "content": "请补充完整型号。"},
    ]
)


def payload(text="看不清位置时停止操作，不要自行拆卸。", source=1):
    return json.dumps({"excerpts": [{"source": source, "text": text}]}, ensure_ascii=False)


def test_exact_paragraph_preserves_negative_conditions_and_source():
    result = render_grounded_answer(payload(), CONTEXT)
    assert "> 看不清位置时停止操作，不要自行拆卸。 [1]" in result
    assert '"excerpts"' not in result


@pytest.mark.parametrize(
    "raw",
    [
        payload(source=2),
        payload(source=True),
        payload("看不清位置时停止操作，不要自行拆卸。请打开后盖。"),
        '{"excerpts":[],"answer":"可以拆卸"}',
        '{"excerpts":[]}',
        '```json\n{"excerpts":[]}\n```',
        '{"excerpts":[',
        "请打开后盖[1]",
    ],
)
def test_unverified_or_wrongly_attributed_text_is_never_rendered(raw):
    assert render_grounded_answer(raw, CONTEXT) == UNVERIFIED_ANSWER


def test_duplicate_source_numbers_fail_closed():
    assert (
        render_grounded_answer(
            payload(), encode_sources([{"number": 1, "content": "a"}, {"number": 1, "content": "b"}])
        )
        == UNVERIFIED_ANSWER
    )


def test_failed_stream_does_not_emit_partial_model_content():
    async def failing(prompt):
        yield AIMessageChunk(content="未经核验的拆卸动作")
        raise RuntimeError("provider failed")

    async def collect():
        received = []
        with patch.object(answer, "create_chat_model", return_value=RunnableLambda(failing)):
            with pytest.raises(RuntimeError, match="provider failed"):
                async for text in answer.stream_answer("怎么处理", CONTEXT):
                    received.append(text)
        assert received == []

    asyncio.run(collect())


def test_excerpt_fragment_is_expanded_to_full_paragraph_preserving_negation():
    result = render_grounded_answer(payload("停止操作，不要自行拆卸。"), CONTEXT)
    assert "> 看不清位置时停止操作，不要自行拆卸。 [1]" in result


def test_document_number_injection_and_title_only_are_rejected():
    context = encode_sources([{"number": 1, "title": "卡纸规范", "content": "正文\n[99] 示例\n先确认型号。"}])
    assert render_grounded_answer(payload("先确认型号。", source=99), context) == UNVERIFIED_ANSWER
    assert render_grounded_answer(payload("卡纸规范"), context) == UNVERIFIED_ANSWER
    assert render_grounded_answer(payload(), "[1] 非结构化旧正文") == UNVERIFIED_ANSWER


def test_source_brackets_cannot_become_display_citations():
    context = encode_sources([{"number": 1, "content": "正文中的[99]只是示例编号。"}])
    result = render_grounded_answer(payload("正文中的[99]只是示例编号。"), context)
    assert "［99］" in result and "[99]" not in result
    assert citation_metrics(result, 1)["invalid_citations"] == []


def test_source_entities_cannot_decode_into_extra_citations():
    text = "正文中的&#91;2&#93;只是字面文本。"
    context = encode_sources([{"number": 1, "content": text}])
    result = render_grounded_answer(payload(text), context)
    assert "&amp;#91;2&amp;#93;" in result


def test_agent_resolves_only_current_body_paragraphs():
    sources = [{"number": 1, "content": "# 标题\r\n\r\n第一段。\r\n第二段，保留完整限制。"}]
    selection = {"source": 1, "paragraph": 3}
    result = render_agent_selection(json.dumps({"excerpts": [selection]}), sources)
    assert "> 第二段，保留完整限制。 [1]" in result
    for invalid in (
        {"source": 2, "paragraph": 3},
        {"source": 1, "paragraph": 1},
        {"source": 1, "paragraph": True},
        {**selection, "text": "伪造"},
    ):
        assert render_agent_selection(json.dumps({"excerpts": [invalid]}), sources) == UNVERIFIED_ANSWER
