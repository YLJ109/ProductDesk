"""一次性 Linux/HTTPS 部署验收；--live 才调用真实向量和对话模型。"""

import argparse
import json
import ssl
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import httpx

from scripts.backup_restore import ROOT, Deployment
from scripts.tls_fixture import create_certificate


def main():
    """仅清理本次随机 Compose 项目与 Milvus 数据库，不重启已有服务。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--image-tag", default="local")
    args = parser.parse_args()
    suffix = uuid4().hex[:10]
    project = f"pd-delivery-{suffix}"
    output = ROOT / "backend/test-artifacts/delivery" / suffix
    output.mkdir(parents=True)
    origin = "https://localhost:18443"
    command = [
        "docker",
        "compose",
        "-f",
        str(ROOT / "deploy/app/compose.yaml"),
        "--env-file",
        str(ROOT / "deploy/app/.env.example"),
        "config",
        "--format",
        "json",
    ]
    config = json.loads(subprocess.check_output(command, cwd=ROOT))
    config["name"] = project
    for kind in ("networks", "volumes"):
        for name, value in config.get(kind, {}).items():
            value["name"] = f"{project}_{name}"
    environment = {
        "DB_PASSWORD": "isolated-deployment-only",
        "AUTH_CODE_SECRET": uuid4().hex + uuid4().hex,
        "COOKIE_SECURE": "true",
        "FRONTEND_BASE_URL": origin,
        "TRUSTED_ORIGINS": json.dumps([origin]),
        "SMTP_USER": "test@example.com",
        "SMTP_PASSWORD": "unused-no-mail",
    }
    vector_client = None
    vector_database = f"delivery_{suffix}"
    if args.live:
        from pymilvus import MilvusClient

        from app.core.config import get_settings

        settings = get_settings()
        # 只将所需部署配置交给一次性容器，不把密钥写入报告或终端。
        for key in (
            "llm_provider",
            "llm_api_base",
            "llm_api_key",
            "llm_model",
            "embedding_provider",
            "embedding_api_base",
            "embedding_api_key",
            "embedding_model",
            "embedding_dimensions",
            "ollama_api_base",
            "ollama_api_key",
            "ollama_model",
            "ollama_embedding_model",
            "ollama_embedding_dimensions",
            "milvus_uri",
            "milvus_token",
        ):
            value = getattr(settings, key)
            if value is not None:
                value = value.get_secret_value() if hasattr(value, "get_secret_value") else str(value)
                if key.endswith("api_base") or key == "milvus_uri":
                    value = value.replace("localhost", "host.docker.internal").replace(
                        "127.0.0.1", "host.docker.internal"
                    )
                environment[key.upper()] = value
        environment["MILVUS_DATABASE"] = vector_database
        vector_client = MilvusClient(uri=str(settings.milvus_uri), token=settings.milvus_token.get_secret_value())
    for name in ("api", "worker", "maintenance", "beat", "migrate"):
        service = config["services"][name]
        service["image"] = f"productdesk-api:{args.image_tag}"
        service.pop("build", None)
        service["environment"].update(environment)
    config["services"]["postgres"]["environment"]["POSTGRES_PASSWORD"] = environment["DB_PASSWORD"]
    web = config["services"]["web"]
    web["image"] = f"productdesk-web:{args.image_tag}"
    web.pop("build", None)
    certificate = create_certificate(output / "tls")
    web["environment"].update(SERVER_NAME="localhost", HTTPS_PORT="18443")
    web["volumes"] = [
        {
            "type": "bind",
            "source": str(ROOT / "deploy/app/nginx/https.conf.template"),
            "target": "/etc/nginx/templates/default.conf.template",
            "read_only": True,
        },
        {"type": "bind", "source": str(output / "tls"), "target": "/etc/nginx/certs", "read_only": True},
    ]
    web["ports"] = [
        {"target": 80, "published": "18088", "host_ip": "127.0.0.1"},
        {"target": 443, "published": "18443", "host_ip": "127.0.0.1"},
    ]
    compose = output / "compose.private.json"
    compose.write_text(json.dumps(config), encoding="utf-8")
    deployment = Deployment(project, compose)
    report = {
        "project": project,
        "live": args.live,
        "load_target_p95_ms": 1000,
        "load_samples": 40,
        "load_concurrency": 4,
        "load_scope": "HTTPS readiness; no model capacity claim",
    }
    vector_created = False
    try:
        if vector_client is not None:
            vector_client.create_database(vector_database)
            vector_created = True
        deployment.run("up", "-d", "--wait", "--wait-timeout", "100")
        context = ssl.create_default_context(cadata=certificate.decode())
        transport = httpx.HTTPTransport(verify=context, trust_env=False, local_address="127.0.0.1")
        with httpx.Client(
            base_url=origin, transport=transport, trust_env=False, timeout=90, headers={"Origin": origin}
        ) as client:
            assert client.get("/health/ready").status_code == 200
            assert client.get("/api/v1/auth/me").status_code == 401
            email, password = f"delivery-{suffix}@example.com", "Delivery-test-123!"
            seed = f"""from app.db.session import SessionLocal
from app.modules.auth.models.user import User
from app.common.utils.security import hash_password
with SessionLocal() as s, s.begin():
    s.add(User(email={email!r}, password_hash=hash_password({password!r})))
"""
            deployment.run("exec", "-T", "api", "python", "-", stdin=seed.encode())
            token = client.get("/api/v1/auth/prelogin/csrf").json()["csrf_token"]
            response = client.post(
                "/api/v1/auth/login/password",
                json={"email": email, "password": password},
                headers={"X-CSRF-Token": token},
            )
            assert response.status_code == 200, response.status_code
            assert "secure" in response.headers["set-cookie"].lower()
            client.headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()["csrf_token"]

            def post(path, **kwargs):
                result = client.post("/api/v1" + path, **kwargs)
                assert result.status_code in (200, 201, 202), (path, result.status_code)
                return result.json()

            workspace = post("/workspaces", json={"name": "交付隔离验收"})["id"]
            prefix = f"/workspaces/{workspace}"
            product = post(prefix + "/products", json={"sku": "PD-TEST-01", "name": "演练打印机"})["id"]
            base = post(prefix + "/knowledge-bases", json={"name": "演练售后资料", "visibility": "workspace"})["id"]
            kb = prefix + f"/knowledge-bases/{base}"
            report["https_password_login_and_permissions"] = True
            if args.live:
                document = post(
                    kb + "/documents",
                    files={
                        "file": (
                            "manual.txt",
                            "PD-TEST-01 演练打印机卡纸处理：先断电，打开后盖，沿纸张方向缓慢取出卡纸，合盖后重新开机。"
                            "若仍卡纸，记录序列号并提交售后工单，不要拆卸加热组件。".encode(),
                            "text/plain",
                        )
                    },
                    data={"product_id": product},
                )
                version = document["version"]["id"]
                for _ in range(90):
                    index = client.get(f"/api/v1{prefix}/jobs/by-version/{version}/index")
                    if index.status_code == 200 and index.json()["status"] == "succeeded":
                        break
                    if index.status_code == 200 and index.json()["status"] == "failed":
                        raise AssertionError("真实索引任务失败；查看本次隔离 Worker 日志")
                    time.sleep(1)
                else:
                    raise AssertionError("索引未在90秒内完成")
                assert post(kb + "/search", json={"query": "打印机卡纸怎么处理", "top_k": 5})
                conversation = post(kb + "/conversations", json={"mode": "agent", "product_id": product})["id"]
                request_id = str(uuid4())
                events, times = [], []
                started = time.perf_counter()
                with client.stream(
                    "POST",
                    f"/api/v1{kb}/conversations/{conversation}/messages/stream",
                    json={
                        "request_id": request_id,
                        "content": "PD-TEST-01 打印机反复卡纸。请查询产品和知识库资料，然后保存一份售后草稿，标题为交付验收。",
                    },
                ) as stream:
                    assert stream.status_code == 200
                    event = ""
                    for line in stream.iter_lines():
                        if line.startswith("event:"):
                            event = line[6:].strip()
                        elif line.startswith("data:"):
                            events.append((event, json.loads(line[5:])))
                            if event == "delta":
                                times.append(time.perf_counter() - started)
                assert not any(name == "error" for name, _ in events), [name for name, _ in events]
                approval = next(payload for name, payload in events if name == "approval")
                approval_path = kb + f"/agent/conversations/{conversation}/runs/{approval['id']}/resume"
                decision = {"decision": "confirm", "draft_version": approval["draft_version"]}
                first = post(approval_path, json=decision)
                second = post(approval_path, json=decision)
                assert first["ticket"]["id"] == second["ticket"]["id"]
                # 本项目独立向量库：模拟索引丢失，关系数据不变，从持久化父片段恢复。
                rebuild_source = f"""from app.modules.rag.vector_store import create_index_store
from scripts.rebuild_vectors import rebuild
s = create_index_store()
try:
    s.client.drop_collection(s.collection_name)
finally:
    s.client.close()
r = rebuild(expected_database={vector_database!r}, apply=True)
assert r["parents"] > 0 and r["children"] > 0
try:
    rebuild(expected_database={vector_database!r}, apply=True)
except ValueError:
    pass
else:
    raise AssertionError("must reject existing collection")
"""
                deployment.run("exec", "-T", "api", "python", "-", stdin=rebuild_source.encode())
                assert post(kb + "/search", json={"query": "打印机卡纸怎么处理", "top_k": 5})
                report["vector_rebuild_and_retrieval"] = True
                report["full_http_business_chain"] = True
                report["sse_text_events"] = len(times)
                report["sse_first_text_seconds"] = round(times[0], 3) if times else None
                report["sse_total_seconds"] = round(time.perf_counter() - started, 3)
            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                page_context = browser.new_context(ignore_https_errors=True)
                page_context.add_cookies(
                    [
                        {"name": cookie.name, "value": cookie.value, "url": origin, "secure": True}
                        for cookie in client.cookies.jar
                    ]
                )
                page = page_context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                for width in (1440, 390):
                    page.set_viewport_size({"width": width, "height": 900})
                    page.goto(origin + f"/w/{workspace}/products")
                    page.get_by_text("演练打印机", exact=True).first.wait_for()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    page.screenshot(path=str(output / f"products-{width}.png"))
                    if args.live:
                        page.goto(
                            origin
                            + f"/support?workspaceId={workspace}&knowledgeBaseId={base}&conversationId={conversation}"
                        )
                        page.get_by_role("textbox", name="问题", exact=True).wait_for()
                        page.locator(".assistant article").first.wait_for()
                        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        page.screenshot(path=str(output / f"chat-{width}.png"))
                assert not errors, errors
                browser.close()
            report["browser_desktop_mobile"] = True

            def sample(_):
                start = time.perf_counter()
                assert client.get("/health/ready").status_code == 200
                return (time.perf_counter() - start) * 1000

            with ThreadPoolExecutor(max_workers=4) as pool:
                durations = sorted(pool.map(sample, range(40)))
            report.update(p50_ms=round(statistics.median(durations), 2), p95_ms=round(durations[37], 2))
            print(json.dumps({"p50_ms": report["p50_ms"], "p95_ms": report["p95_ms"]}), flush=True)
            for service in ("redis", "postgres"):
                try:
                    deployment.run("stop", service)
                    assert client.get("/health/live").status_code == 200
                    started = time.perf_counter()
                    assert client.get("/health/ready", timeout=8).status_code == 503
                    report[f"{service}_failure_seconds"] = round(time.perf_counter() - started, 3)
                finally:
                    deployment.run("start", service)
                for _ in range(30):
                    if client.get("/health/ready").status_code == 200:
                        break
                    time.sleep(1)
                else:
                    raise AssertionError(f"{service} 未恢复")
        assert report["p95_ms"] < report["load_target_p95_ms"]
        report["completed"] = True
        (output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report))
    finally:
        # 每个清理步骤独立执行；日志失败也不能跳过容器、私密配置和向量库清理。
        cleanup_errors = []

        def cleanup(label, action):
            try:
                action()
            except Exception:
                cleanup_errors.append(label)

        cleanup(
            "logs",
            lambda: (output / "containers.log").write_bytes(deployment.run("logs", "--no-color", "--tail", "100")),
        )
        cleanup("compose", lambda: deployment.run("down", "--volumes", "--remove-orphans"))
        cleanup("private_config", lambda: compose.unlink(missing_ok=True))
        cleanup("fixture_key", lambda: (output / "tls/privkey.pem").unlink(missing_ok=True))
        if vector_client is not None:
            if vector_created:

                def remove_vectors():
                    vector_client.use_database(vector_database)
                    for collection in vector_client.list_collections():
                        vector_client.drop_collection(collection)
                    vector_client.use_database("default")
                    vector_client.drop_database(vector_database)

                cleanup("vectors", remove_vectors)
            cleanup("vector_client", vector_client.close)
        report["cleanup_errors"] = cleanup_errors
        (output / "result.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        if cleanup_errors:
            raise RuntimeError("隔离资源清理未完成：" + ", ".join(cleanup_errors))


if __name__ == "__main__":
    main()
