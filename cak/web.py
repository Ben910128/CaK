"""Local, single-user approval app. Only explicit Web decisions can publish."""

import json
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .agent import Agent
from .project import encode
from .sas import hidden

WEB = Path(__file__).resolve().parents[1] / "web"


def create(root, port):
    lock = threading.Lock()
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, data, mime="application/json"):
            b = data if isinstance(data, bytes) else data.encode("utf8")
            self.send_response(code)
            self.send_header(
                "Content-Type", mime if mime == "application/zip" else mime + "; charset=utf-8"
            )
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(b)

        def allowed(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.allowed():
                return self.send_error(403)
            key = urlsplit(self.path).path
            if key == "/":
                return self.reply(
                    200,
                    (WEB / "index.html").read_text(encoding="utf8").replace("__TOKEN__", token),
                    "text/html",
                )
            if key in (
                "/app.js",
                "/intake.js",
                "/intake.css",
                "/app.css",
                "/fields.js",
                "/knowledge.js",
                "/knowledge.css",
                "/delivery.js",
                "/delivery.css",
                "/ground.js",
                "/ground.css",
            ):
                return self.reply(
                    200,
                    (WEB / key[1:]).read_bytes(),
                    "text/javascript" if key.endswith("js") else "text/css",
                )
            self.send_error(404)

        def do_POST(self):
            if not (
                self.path == "/api"
                and self.allowed()
                and self.headers.get("Origin") == "http://" + self.headers["Host"]
                and self.headers.get("X-Review") == token
            ):
                return self.send_error(403)
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= 5000000:
                    raise ValueError("请求长度不正确")
                x = json.loads(self.rfile.read(size))
                with lock:
                    if x["action"] in (
                        "env",
                        "configure",
                        "connection",
                        "lookup",
                        "sync",
                        "prepare",
                        "fetch",
                        "import",
                    ):
                        if not hasattr(self.server, "operation"):
                            raise ValueError("请用业务项目入口 setup 启用采集")
                        if self.server.agent:
                            self.server.agent.close()
                            self.server.agent = None
                        return self.reply(200, encode(self.server.operation(x)))
                    write = x["action"] in [
                        "save",
                        "publish",
                        "approveMacro",
                        "knowledge",
                        "reference",
                        "submit",
                    ]
                    if write or x["action"] in ("project", "delivery") or not self.server.agent:
                        if self.server.agent:
                            self.server.agent.close()
                        self.server.agent = None
                        self.server.agent = Agent(root)
                    a = self.server.agent
                    if write:
                        try:
                            result = a.review(x)
                        finally:
                            a.close()
                            self.server.agent = None
                    else:
                        result = a.query(x)
                    if x["action"] == "delivery":
                        payload = result
                    else:
                        payload = encode(result)
                self.reply(
                    200,
                    payload,
                    "application/zip" if x["action"] == "delivery" else "application/json",
                )
            except Exception as e:
                self.reply(400, encode(dict(error=hidden(str(e)) or "数据格式不符合要求")))

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.agent = None
    return server


def serve(root, port, browser):
    with create(root, port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        print("CaK ·", root, " · Ctrl+C 停止")
        if browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if server.agent:
                server.agent.close()
