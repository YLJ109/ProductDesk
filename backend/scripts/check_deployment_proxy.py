"""验证隔离 Nginx 代理；模拟上游，不访问业务数据或真实模型。"""

import argparse
import ssl
import time
from pathlib import Path

import httpx


def check_proxy(base_url: str, context: ssl.SSLContext | bool = True):
    """检查 SPA、API 路径、请求头、分段到达及断开传播。"""
    transport = httpx.HTTPTransport(verify=context, trust_env=False, local_address="127.0.0.1")
    with httpx.Client(base_url=base_url, timeout=10, trust_env=False, transport=transport) as client:
        response = client.get("/support/knowledge")
        assert response.status_code == 200 and "ProductDesk proxy fixture" in response.text
        response = client.get("/api/v1/missing")
        assert response.status_code == 404 and response.json()["detail"] == "not found"
        headers = {"Origin": base_url, "Cookie": "probe=synthetic", "X-CSRF-Token": "synthetic"}
        response = client.post("/api/v1/probe-headers", headers=headers, json={})
        assert all(response.json()[key] == value for key, value in headers.items())
        assert response.json()["Host"] == base_url.split("://", 1)[1]
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        assert response.headers["server"] == "nginx"
        response = client.post(
            "/api/v1/probe-headers",
            json={},
            headers={"X-Forwarded-For": "203.0.113.99", "X-Real-IP": "203.0.113.99", "X-Forwarded-Proto": "forged"},
        )
        forwarded = response.json()
        assert forwarded["X-Forwarded-For"] == forwarded["X-Real-IP"]
        assert "203.0.113.99" not in forwarded["X-Forwarded-For"]
        assert forwarded["X-Forwarded-Proto"] == base_url.split(":", 1)[0]
        response = client.get("/api/v1/probe-path?scope=one%2Ftwo&page=2")
        assert response.json()["path"] == "/api/v1/probe-path?scope=one%2Ftwo&page=2"
        response = client.post("/api/v1/probe-headers", content=b"x" * (21 * 1024 * 1024 + 1))
        assert response.status_code == 413, response.status_code
        started = time.monotonic()
        times = []
        with client.stream("POST", "/api/v1/probe-stream", json={}) as stream:
            assert stream.headers["content-type"].startswith("text/event-stream")
            for line in stream.iter_lines():
                if line.startswith("data:"):
                    times.append(time.monotonic() - started)
        assert len(times) == 3 and times[0] < 1.5 and times[1] - times[0] > 1.5, times
        with client.stream("POST", "/api/v1/probe-disconnect", json={}) as stream:
            next(stream.iter_lines())
        for _ in range(20):
            if client.get("/api/v1/probe-state").json()["disconnected"]:
                break
            time.sleep(0.2)
        else:
            raise AssertionError("客户端断开未传到上游")
    print(f"代理验收通过：SPA、API 404、Cookie/CSRF/Origin、SSE 分段 {times} 秒、断开传播。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8089")
    parser.add_argument("--ca-file", type=Path)
    args = parser.parse_args()
    context = ssl.create_default_context(cafile=str(args.ca_file)) if args.ca_file else True
    check_proxy(args.base_url, context)


if __name__ == "__main__":
    main()
