"""主要API成功响应均声明JSON模型或明确流式协议。"""

from app.main import app


def test_success_responses_have_explicit_contract():
    failures = []
    for path, methods in app.openapi()["paths"].items():
        for method, operation in methods.items():
            if not isinstance(operation, dict):
                continue
            for code, response in operation.get("responses", {}).items():
                if not code.startswith("2") or code == "204":
                    continue
                for media, content in response.get("content", {}).items():
                    if not content.get("schema"):
                        failures.append((method, path, code, media))
    assert failures == []
