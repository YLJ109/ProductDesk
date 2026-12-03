"""随机隔离Nginx容器验收HTTP/HTTPS；不访问业务库、用户证书或真实模型。"""

import json
import ssl
import subprocess
import time
from uuid import uuid4

import httpx

from scripts.backup_restore import ROOT, Deployment
from scripts.check_deployment_proxy import check_proxy
from scripts.tls_fixture import create_certificate


def main():
    suffix = uuid4().hex[:12]
    project = "pd-nginx-" + suffix
    output = ROOT / "backend/test-artifacts/nginx" / suffix
    output.mkdir(parents=True)
    config = json.loads(
        subprocess.check_output(
            ["docker", "compose", "-f", str(ROOT / "deploy/app/smoke/compose.yaml"), "config", "--format", "json"],
            cwd=ROOT,
        )
    )
    config["name"] = project
    for key, value in config.get("networks", {}).items():
        value["name"] = project + "_" + key
    web = config["services"]["web"]
    web["ports"] = [{"target": 80, "published": "0", "host_ip": "127.0.0.1"}]
    compose = output / "compose.json"
    compose.write_text(json.dumps(config), encoding="utf-8")
    deployment = Deployment(project, compose)

    def port(target):
        return int(deployment.run("port", "web", str(target)).decode().strip().rsplit(":", 1)[1])

    def ready(url, context=True):
        for _ in range(30):
            try:
                if httpx.get(url, timeout=2, trust_env=False, verify=context).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.2)
        raise AssertionError("Nginx fixture did not become ready")

    try:
        deployment.run("up", "-d")
        deployment.run("exec", "-T", "web", "nginx", "-t")
        base = f"http://localhost:{port(80)}"
        ready(base)
        check_proxy(base)
        certificate = create_certificate(output / "tls")
        context = ssl.create_default_context(cadata=certificate.decode())
        web["ports"].append({"target": 443, "published": "0", "host_ip": "127.0.0.1"})
        for volume in web["volumes"]:
            if volume["target"] == "/etc/nginx/templates/default.conf.template":
                volume["source"] = str(ROOT / "deploy/app/nginx/https.conf.template")
        web["volumes"].append(
            {"type": "bind", "source": str(output / "tls"), "target": "/etc/nginx/certs", "read_only": True}
        )
        # 随机端口由Docker分配；先启动确定端口，再仅重建本轮web设置外部跳转端口。
        compose.write_text(json.dumps(config), encoding="utf-8")
        deployment.run("up", "-d", "web")
        tls_port = port(443)
        web["environment"]["HTTPS_PORT"] = str(tls_port)
        # 避免重建时改变随机端口。
        for entry in web["ports"]:
            entry["published"] = str(port(entry["target"]))
        compose.write_text(json.dumps(config), encoding="utf-8")
        deployment.run("up", "-d", "web")
        base = f"https://localhost:{tls_port}"
        ready(base, context)
        deployment.run("exec", "-T", "web", "nginx", "-t")
        response = httpx.get(f"http://localhost:{port(80)}/support?view=one", trust_env=False, follow_redirects=False)
        assert response.status_code == 308 and response.headers["location"] == base + "/support?view=one"
        check_proxy(base, context)
        (output / "result.json").write_text(
            json.dumps(
                {
                    "http": True,
                    "https": True,
                    "redirect": True,
                    "scope": "isolated simulated upstream; no model or production data",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(
            "Nginx HTTP/HTTPS, redirect, routing, security headers, forwarding boundary, 413, SSE and disconnect passed"
        )
    finally:
        try:
            (output / "containers.log").write_bytes(deployment.run("logs", "--no-color", "--tail", "50"))
        finally:
            try:
                deployment.run("down", "--volumes", "--remove-orphans")
            finally:
                # 本轮短期私钥不留作部署证书。
                (output / "tls/privkey.pem").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
