"""记录和比较接口结构；不发送请求，不连接外部服务。"""

import argparse
import json
from hashlib import sha256
from pathlib import Path

DEFAULT_BASELINE = Path(__file__).resolve().parents[2] / "docs/contracts/p6-ticket-history-api-baseline.json"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def fingerprint(value: object) -> str:
    """将结构转为稳定摘要，不保存请求数据或凭据。"""
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()


def read_contract() -> dict:
    """加载路由并读取 OpenAPI，不启动服务器。"""
    from app.main import app

    schema = app.openapi()
    operations = {}
    for path, path_item in schema["paths"].items():
        for method, operation in path_item.items():
            if method not in HTTP_METHODS:
                continue
            values = {
                "parameters": operation.get("parameters", []),
                "path_parameters": path_item.get("parameters", []),
                "requestBody": operation.get("requestBody"),
                "responses": operation.get("responses", {}),
                "security": operation.get("security", schema.get("security", [])),
            }
            operations[f"{method.upper()} {path}"] = fingerprint(values)

    components = schema.get("components", {})
    definitions = {name: fingerprint(value) for name, value in components.get("schemas", {}).items()}
    return {
        "format_version": 1,
        "operations": operations,
        "schemas": definitions,
        "security_schemes": fingerprint(components.get("securitySchemes", {})),
    }


def compare(baseline: dict, current: dict) -> list[str]:
    """返回结构差异；差异需审查，不自动更新基线。"""
    differences = []
    for category in ("operations", "schemas"):
        previous, latest = baseline[category], current[category]
        differences.extend(f"移除 {category}: {name}" for name in sorted(previous.keys() - latest.keys()))
        differences.extend(f"新增 {category}: {name}" for name in sorted(latest.keys() - previous.keys()))
        differences.extend(
            f"变化 {category}: {name}"
            for name in sorted(previous.keys() & latest.keys())
            if previous[name] != latest[name]
        )
    if baseline["security_schemes"] != current["security_schemes"]:
        differences.append("变化 security_schemes")
    return differences


def main():
    parser = argparse.ArgumentParser(description="重构前后接口结构对比，不代替行为和权限测试")
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--record", action="store_true", help="首次创建基线；已有文件不覆盖")
    args = parser.parse_args()
    current = read_contract()

    if args.record:
        args.baseline.parent.mkdir(parents=True, exist_ok=True)
        with args.baseline.open("x", encoding="utf-8") as target:
            target.write(json.dumps(current, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        print(f"已记录 {len(current['operations'])} 个操作、{len(current['schemas'])} 个模型：{args.baseline}")
        return

    if not args.baseline.is_file():
        raise SystemExit("基线不存在，请先运行 --record；不要在重写后将新代码冒充旧基线")
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    differences = compare(baseline, current)
    for difference in differences:
        print(difference)
    if differences:
        raise SystemExit("接口结构存在差异，请审查；文档描述或模型名称变化也可能触发差异")
    print("通过：接口结构与基线一致；不代表权限、SSE内容或业务行为已验证")


if __name__ == "__main__":
    main()
