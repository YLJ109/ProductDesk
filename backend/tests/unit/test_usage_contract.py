"""使用 pytest 参数化验证供应商用量的未知值边界。"""

import pytest

from app.modules.conversations.usage import normalize_usage


@pytest.mark.parametrize("invalid", [None, True, -1, 1.5, "20", {}, []])
def test_invalid_usage_is_unknown(invalid):
    """不把布尔值、负数或字符串当作可计费 token。"""
    assert normalize_usage({"input_tokens": invalid}) == (None, None, None)


def test_missing_total_is_not_invented():
    """没有供应商总量时不自行求和制造已知值。"""
    assert normalize_usage({"input_tokens": 2, "output_tokens": 3}) == (2, 3, None)
