"""只用于隔离代理验收的上游，不作为应用业务接口部署。"""

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

state = {"disconnected": False}


class Handler(BaseHTTPRequestHandler):
    """以可测量间隔产生事件，并记录下游断开是否传到上游。"""

    def do_GET(self):
        if self.path.startswith("/api/v1/probe-path?"):
            self.reply(200, {"path": self.path})
        elif self.path == "/api/v1/probe-state":
            self.reply(200, state)
        else:
            self.reply(404, {"detail": "not found"})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/api/v1/probe-headers":
            self.reply(
                200,
                {
                    key: self.headers.get(key)
                    for key in (
                        "Origin",
                        "Cookie",
                        "X-CSRF-Token",
                        "Host",
                        "X-Real-IP",
                        "X-Forwarded-For",
                        "X-Forwarded-Proto",
                    )
                },
            )
            return
        if self.path not in ("/api/v1/probe-stream", "/api/v1/probe-disconnect"):
            self.reply(404, {"detail": "not found"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        cancel = self.path.endswith("disconnect")
        if cancel:
            state["disconnected"] = False
        try:
            for number in range(40 if cancel else 3):
                self.wfile.write(f"data: {number}\n\n".encode())
                self.wfile.flush()
                time.sleep(0.2 if cancel else 2)
        except (BrokenPipeError, ConnectionResetError):
            if cancel:
                state["disconnected"] = True

    def reply(self, status, body):
        content = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
