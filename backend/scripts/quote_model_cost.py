"""按公开价目对已有报告作场景估算，不把推定模式当供应商实际账单。"""

import argparse
import json
from decimal import Decimal
from pathlib import Path

PRICING = Path(__file__).resolve().parents[1] / "evals/qwen-plus-pricing-cn.json"


def quote(report, *, mode):
    """未知用量保持未知；超过支持档位或模型不匹配时拒绝估价。"""
    if report.get("completed") is not True or not report.get("samples"):
        raise ValueError("只估算已结束且含调用记录的实验，未完成或空报告不能计作零费用")
    pricing = json.loads(PRICING.read_text(encoding="utf-8"))
    if mode not in pricing["output_per_million"]:
        raise ValueError("必须明确选择思考模式")
    if report["provider"] != pricing["provider"] or report["model"] != pricing["model"]:
        raise ValueError("报告供应商或模型与价目不匹配")
    amount, unknown = Decimal(0), 0
    for sample in report["samples"]:
        records = sample.get("usage", [])
        if not records:
            unknown += 1
        for usage in records:
            if usage["provider"] != pricing["provider"] or usage["model"] != pricing["model"]:
                raise ValueError("用量记录与价目不匹配")
            incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
            if incoming is None or outgoing is None:
                unknown += 1
                continue
            if type(incoming) is not int or type(outgoing) is not int or incoming < 0 or outgoing < 0:
                raise ValueError("用量必须是非负整数")
            if incoming > pricing["max_input_tokens"]:
                raise ValueError("输入超出支持价格档位，拒绝套用低档价格")
            amount += (
                incoming * Decimal(pricing["input_per_million"])
                + outgoing * Decimal(pricing["output_per_million"][mode])
            ) / 1000000
    return {
        "estimated_amount": str(amount) if not unknown else None,
        "known_usage_subtotal": str(amount),
        "unknown_records_or_samples": unknown,
        "currency": pricing["currency"],
        "assumed_mode": mode,
        "assumed_region": pricing["region"],
        "price_source": pricing["source"],
        "price_verified_on": pricing["verified_on"],
        "scope": pricing["scope"],
        "actual_invoice_amount": None,
        "embedding_included": False,
    }


def main():
    """只读取报告并向stdout输出估价，不改原始报告或部署配置。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--mode", choices=["non_thinking", "thinking"], required=True)
    args = parser.parse_args()
    print(json.dumps(quote(json.loads(args.report.read_text(encoding="utf-8")), mode=args.mode), ensure_ascii=False))


if __name__ == "__main__":
    main()
