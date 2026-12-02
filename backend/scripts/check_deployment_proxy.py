"""验证隔离 Caddy 代理；模拟上游，不访问业务数据或真实模型。"""

import time

import httpx


def main():
    """检查 SPA、API 路径、请求头、分段到达及断开传播。"""
    with httpx.Client(base_url="http://localhost:8089", timeout=10, trust_env=False) as client:
        response = client.get("/support/knowledge")
        assert response.status_code == 200 and "ProductDesk proxy fixture" in response.text
        response = client.get("/api/v1/missing")
        assert response.status_code == 404 and response.json()["detail"] == "not found"
        headers = {"Origin": "http://localhost:8089", "Cookie": "probe=synthetic", "X-CSRF-Token": "synthetic"}
        response = client.post("/api/v1/probe-headers", headers=headers, json={})
        assert all(response.json()[key] == value for key, value in headers.items())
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


if __name__ == "__main__":
    main()
