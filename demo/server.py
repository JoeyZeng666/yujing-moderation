"""Serve the local 语境 demo. No datasets or model files are served directly."""

import argparse
import hmac
import json
import secrets
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from urllib.request import ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "script"))

from kev.common import CATALOG, REPORT, compact, read_json  # noqa: E402
from runtime import Runtime  # noqa: E402
from samples import page  # noqa: E402

HOST = "127.0.0.1"
APP = "yujing-kev-1"
STATIC = {
    "index.html": "text/html",
    "app.js": "text/javascript",
    "charts.js": "text/javascript",
    "cases.js": "text/javascript",
    "quick.js": "text/javascript",
    "ui.js": "text/javascript",
    "style.css": "text/css",
    "brand.svg": "image/svg+xml",
}


class LocalServer(ThreadingHTTPServer):
    # On Windows, socket reuse could allow a second process to bind the same port.
    allow_reuse_address = sys.platform != "win32"


class Handler(BaseHTTPRequestHandler):
    server_version = "Yujing"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def log_message(self, *args):
        # The request URL may contain private search terms.
        pass

    def respond(self, status, body, mime="application/json"):
        payload = body if isinstance(body, bytes) else compact(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(payload)

    def allowed(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        origin = self.headers.get("Origin")
        return (
            host in {f"{HOST}:{port}", f"localhost:{port}"}
            and origin in {None, f"http://{host}"}
            and self.headers.get("Sec-Fetch-Site") not in {"cross-site"}
        )

    def do_GET(self):
        if not self.allowed():
            return self.respond(403, {"error": "只接受本机同源请求。"})
        try:
            req = urlsplit(self.path)
            name = "index.html" if req.path == "/" else req.path.removeprefix("/")
            if name in STATIC:
                return self.respond(200, (HERE / "site" / name).read_bytes(), STATIC[name])
            if req.path == "/api/status":
                runner = self.server.runtime
                return self.respond(
                    200,
                    {
                        "app": APP,
                        "state": runner.state,
                        "device": runner.device,
                        "model": self.server.report["model"],
                        "epoch": self.server.report["epoch"],
                    },
                )
            if req.path == "/api/report":
                return self.respond(200, self.server.report)
            if req.path == "/api/cases":
                return self.respond(200, page(dict(parse_qsl(req.query, max_num_fields=16))))
            self.respond(404, {"error": "未找到资源。"})
        except ValueError as exc:
            self.respond(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self.respond(500, {"error": "请检查结果文件和分页索引是否完整。"})

    def do_POST(self):
        if not self.allowed():
            return self.respond(403, {"error": "只接受本机同源请求。"})
        if self.path == "/api/stop":
            if not hmac.compare_digest(
                self.headers.get("X-Stop-Key", "").encode(), self.server.token.encode()
            ):
                return self.respond(403, {"error": "停止口令不符。"})
            self.respond(200, {"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if self.path != "/api/compare":
            return self.respond(404, {"error": "未找到接口。"})
        if self.headers.get_content_type() != "application/json":
            return self.respond(415, {"error": "需要 JSON 格式。"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 16384:
                return self.respond(413, {"error": "输入为空或过长。"})
            data = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("text"), str):
                raise ValueError("请输入聊天文本。")
            self.respond(200, self.server.runtime.compare(data["text"]))
        except BlockingIOError:
            self.respond(429, {"error": "当前请求较多，请稍后再试。"})
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.respond(400, {"error": "无法读取输入的 JSON。"})
        except ValueError as exc:
            self.respond(400, {"error": str(exc)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            traceback.print_exc()
            self.respond(503, {"error": "本机推理未完成，请检查模型文件、依赖和可用内存。"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8768)
    parser.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    parser.add_argument("--warm", action="store_true", help="后台预加载推理模型")
    parser.add_argument("--open", action="store_true", help="在浏览器打开网页")
    parser.add_argument("--stop", action="store_true", help="关闭当前目录启动的本机服务")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("端口无效。")
    base = f"http://{HOST}:{args.port}/"
    key = HERE / ".runtime" / f"{args.port}.key"
    client = build_opener(ProxyHandler({}))
    running = False
    if key.is_file() and (args.open or args.stop):
        try:
            with client.open(base + "api/status", timeout=2) as response:
                running = json.load(response).get("app") == APP
        except (OSError, ValueError):
            pass
    if args.open and running and not args.stop:
        webbrowser.open(base)
        return
    if args.stop:
        if not running:
            print("该项目没有正在运行的服务。")
            return
        req = Request(base + "api/stop", data=b"", headers={"X-Stop-Key": key.read_text("ascii")})
        with client.open(req, timeout=5) as response:
            if json.load(response).get("ok"):
                print("已停止语境服务。")
        return
    if not REPORT.is_file() or not CATALOG.is_file():
        parser.error("请先运行 script/evaluate.py 构建报告与索引。")
    try:
        server = LocalServer((HOST, args.port), Handler)
    except OSError:
        parser.error("端口正被占用，请使用 --port 选择其他端口。")
    with server:
        server.runtime = Runtime(args.device)
        server.report = read_json(REPORT)
        server.token = secrets.token_hex(32)
        key.parent.mkdir(exist_ok=True)
        key.write_text(server.token, encoding="ascii")
        try:
            print(f"语境  ·  {base}  ·  Ctrl+C 退出", flush=True)
            if args.warm:
                threading.Thread(target=server.runtime.load, daemon=True).start()
            if args.open:
                webbrowser.open(base)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if key.exists() and key.read_text("ascii") == server.token:
                key.unlink()


if __name__ == "__main__":
    main()
