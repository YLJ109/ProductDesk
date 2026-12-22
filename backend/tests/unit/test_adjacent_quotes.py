import json

import pytest

from app.modules.rag.grounding import UNVERIFIED_ANSWER, encode_sources, render_grounded_answer


def render(text, source=1):
    context = encode_sources([{"number": 1, "content": "# 标题\n先断电。\n仅限技术人员。\n检查。\n复位。"}])
    return render_grounded_answer(json.dumps({"excerpts": [{"source": source, "text": text}]}), context)


def test_exact_neighbors():
    assert render("先断电。\n仅限技术人员。").count("[1]") == 2
    assert render("先断电。\n仅限技术人员。", 2) == UNVERIFIED_ANSWER


@pytest.mark.parametrize(
    "text",
    [
        "先断电。\n检查。",
        "仅限技术人员。\n先断电。",
        "先断电。\n仅限技术人员",
        "# 标题\n先断电。",
        "先断电。\n仅限技术人员。\n检查。\n复位。",
    ],
)
def test_noncontiguous_or_unsafe(text):
    assert render(text) == UNVERIFIED_ANSWER
