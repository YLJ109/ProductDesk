"""估价不能把未知当免费，不能跨模型或档位套价。"""

import pytest

from scripts.quote_model_cost import quote


def report(incoming=1000, outgoing=200):
    return {
        "completed": True,
        "provider": "bailian",
        "model": "qwen-plus",
        "samples": [
            {
                "usage": [
                    {"provider": "bailian", "model": "qwen-plus", "input_tokens": incoming, "output_tokens": outgoing}
                ]
            }
        ],
    }


def test_public_quote_is_explicit_scenario_not_invoice():
    result = quote(report(), mode="non_thinking")
    assert result["estimated_amount"] == "0.0012"
    assert result["actual_invoice_amount"] is None
    assert quote(report(), mode="thinking")["estimated_amount"] == "0.0024"


def test_unknown_usage_stays_unknown():
    assert quote(report(None), mode="non_thinking")["estimated_amount"] is None


def test_incomplete_or_empty_report_cannot_look_free():
    data = report()
    data["completed"] = False
    with pytest.raises(ValueError, match="零费用"):
        quote(data, mode="non_thinking")
    data.update(completed=True, samples=[])
    with pytest.raises(ValueError, match="零费用"):
        quote(data, mode="non_thinking")


def test_incompatible_model_and_price_tier_are_rejected():
    with pytest.raises(ValueError, match="档位"):
        quote(report(128001), mode="non_thinking")
    data = report()
    data["model"] = "other-model"
    with pytest.raises(ValueError, match="不匹配"):
        quote(data, mode="non_thinking")
