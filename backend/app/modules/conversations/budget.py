"""应用层保守预算，不代替供应商账单或精确tokenizer。"""

import logging
from decimal import Decimal
from threading import Lock

logger = logging.getLogger(__name__)


class ModelBudgetExceeded(ValueError):
    """在下一次外部请求之前拒绝超出预算的调用。"""


class CallBudget:
    """以序列化输入UTF-8字节加输出上限预留，失败也不返还预留。"""

    def __init__(self, max_units: int, *, prices=None, max_cost=None):
        if max_units < 1:
            raise ValueError("预算必须大于零")
        self.max_units = max_units
        self.prices = tuple(Decimal(str(p)) for p in prices) if prices is not None else None
        self.max_cost = Decimal(str(max_cost)) if max_cost is not None else None
        if self.prices is not None and (len(self.prices) != 2 or any(not p.is_finite() or p < 0 for p in self.prices)):
            raise ValueError("价格必须是非负有限的输入/输出每百万token单价")
        if self.max_cost is not None and (not self.max_cost.is_finite() or self.max_cost <= 0):
            raise ValueError("费用上限必须为正有限数")
        if self.max_cost is not None and self.prices is None:
            raise ModelBudgetExceeded("当前模型未配置价格，无法执行费用预算")
        self.units, self.reserved_cost, self._seen = 0, Decimal(0), set()
        self._lock = Lock()

    def reserve(self, run_id, input_bytes, output_tokens):
        """同一回调只预留一次；并发调用原子检查再增加。"""
        with self._lock:
            if run_id in self._seen:
                return
            units = input_bytes + output_tokens + 256
            cost = (
                ((input_bytes + 256) * self.prices[0] + output_tokens * self.prices[1]) / 1000000
                if self.prices
                else Decimal(0)
            )
            if self.units + units > self.max_units:
                # 只记计数，不记录提示词、工具正文或凭据。
                logger.warning(
                    "model_budget_rejected calls=%s reserved_units=%s next_input_bytes=%s "
                    "next_output_tokens=%s requested_units=%s max_units=%s",
                    len(self._seen),
                    self.units,
                    input_bytes,
                    output_tokens,
                    units,
                    self.max_units,
                )
                raise ModelBudgetExceeded("本轮累计处理量已达上限，请新建会话或减少资料范围后重试")
            if self.max_cost is not None and self.reserved_cost + cost > self.max_cost:
                raise ModelBudgetExceeded("本轮模型费用预留已达上限")
            self.units += units
            self.reserved_cost += cost
            self._seen.add(run_id)


def reported_cost(input_tokens, output_tokens, prices):
    """供应商缺失用量或价格时返回未知，不能用零伪装免费。"""
    if input_tokens is None or output_tokens is None or prices is None:
        return None
    return (
        Decimal(input_tokens) * Decimal(str(prices[0])) + Decimal(output_tokens) * Decimal(str(prices[1]))
    ) / 1000000
