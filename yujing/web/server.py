"""Loopback HTTP application. Explicit routes, bounded requests, no chat logging."""

from __future__ import annotations

import contextlib
import json
import secrets
import sqlite3
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import urlsplit

from yujing.datasets.schema import workbook_path
from yujing.datasets.workbook import sync
from yujing.domain.text import parse
from yujing.inference.release import active, display_name
from yujing.inference.runtime import Session, create_predictor
from yujing.paths import LOGS, OUT, STATIC
from yujing.tencent import CloudError, Tencent
from yujing.web import grades
from yujing.web.catalog import connect, query

APP = "context-lab/v1"
MAX_BODY = 12_000
MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".png": "image/png",
}
ASSETS = {
    "/": STATIC / "index.html",
    "/brand.svg": STATIC / "brand.svg",
    "/app.css": STATIC / "app.css",
    "/api/metrics": OUT / "view/metrics.json",
    "/api/competition": OUT / "view/competition.json",
    "/competition.csv": OUT / "腾讯云对比.csv",
    "/grades.csv": OUT / "分级对比.csv",
    "/api/independent": OUT / "view/independent.json",
    "/api/cpu": OUT / "view/deployment.json",
    "/scores.csv": OUT / "训练对比.csv",
    "/audit.csv": OUT / "独立验收对比.csv",
    "/chart.png": OUT / "训练对比.png",
    "/chart3.png": OUT / "真实验收.png",
    "/chart4.png": OUT / "规避测试.png",
    "/chart5.png": OUT / "部署实测.png",
}
for subfolder, extension in [("js", "js"), ("css", "css")]:
    for asset in (STATIC / subfolder).glob(f"*.{extension}"):
        ASSETS[f"/{subfolder}/{asset.name}"] = asset


class Server(ThreadingHTTPServer):
    """Each server owns its model state. A report server never imports a tensor library."""

    daemon_threads = True
    request_queue_size = 32

    def __init__(self, port: int, backend: str = "report", *, database: Path | None = None):
        self.backend = backend
        self.database = database
        self.tencent = Tencent() if backend != "report" else None
        self.excel_error = ""
        self.session: Session | None = None
        self.load_lock = Lock()
        self.stop_key = secrets.token_hex(24)
        super().__init__(("127.0.0.1", port), Handler)
        self.allowed = {f"127.0.0.1:{self.server_port}", f"localhost:{self.server_port}"}

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}/"

    def get_session(self) -> Session:
        """Create the model on the first valid prediction request, never during page views."""
        if self.backend == "report":
            raise RuntimeError("只读报告没有推理后端。")
        if self.session is None:
            with self.load_lock:
                if self.session is None:
                    self.session = Session(create_predictor(self.backend))
                    print(
                        "模型已就绪", self.session.info.name, self.session.info.device, flush=True
                    )
        return self.session

    def sync_excel(self) -> dict:
        if self.database is not None:
            raise RuntimeError("此服务使用固定数据源。")
        try:
            status = sync()
        except (ValueError, RuntimeError) as exc:
            self.excel_error = str(exc)[:200]
        except (OSError, sqlite3.Error):
            self.excel_error = "无法读取 Excel 或替换索引，请核对路径、保存状态及文件权限。"
        except Exception as exc:
            print("Excel 校验失败", type(exc).__name__, file=sys.stderr)
            self.excel_error = "无法解析工作簿，请检查文件格式与表格中的数据类型。"
        else:
            self.excel_error = ""
            return status
        raise ValueError(self.excel_error)

    def status(self) -> dict:
        is_report = self.backend == "report"
        local = None if is_report else active()
        label = display_name(local["family"]) if local else "未安装实时模型"
        return {
            "app": APP,
            "backend": self.backend,
            "tencent": bool(self.tencent and self.tencent.config.available()),
            "ready": True,
            "loaded": self.session is not None,
            "error": False,
            "model": "只读报告" if is_report else label,
            "benchmark": local["lock"] if local else None,
            "mode": "report" if is_report else local["family"] if local else "kev",
            "device": self.session.info.device if self.session else self.backend.upper(),
        }


class Handler(BaseHTTPRequestHandler):
    server: Server

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, *_args) -> None:
        # Query strings can contain sensitive search text.
        pass

    def respond(self, data, code: int = 200, mime: str = MIME[".json"]) -> None:
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
        )
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self.wfile.write(data)

    def allowed(self) -> bool:
        host = self.headers.get("Host")
        return host in self.server.allowed and self.headers.get("Origin") in (
            None,
            f"http://{host}",
        )

    def do_GET(self) -> None:
        if not self.allowed():
            return self.respond({}, 403)
        address = urlsplit(self.path)
        path = address.path
        if path == "/api/status":
            return self.respond(self.server.status())
        if path in grades.ROUTES:
            try:
                with contextlib.closing(connect(self.server.database)) as db:
                    return self.respond(grades.query(db, path, address.query))
            except ValueError as exc:
                return self.respond({"error": str(exc)}, 400)
            except (OSError, sqlite3.Error):
                return self.respond({"error": "分级记录暂时不可用。"}, 503)
        if path in ("/api/catalog", "/api/catalog/meta", "/api/examples", "/api/draw"):
            try:
                result = query(path, address.query, database=self.server.database)
                if path == "/api/catalog/meta":
                    result["excel_error"] = self.server.excel_error
                    result["can_sync"] = self.server.database is None and workbook_path().is_file()
                return self.respond(result)
            except ValueError as exc:
                return self.respond({"error": str(exc)}, 400)
            except Exception as exc:
                print("数据索引读取失败", type(exc).__name__, file=sys.stderr)
                return self.respond({"error": "数据索引暂时不可用。"}, 503)
        resource = ASSETS.get(path)
        if not resource or not resource.is_file():
            return self.respond({}, 404)
        raw = resource.read_bytes()
        if path == "/":
            raw = raw.replace(b"__YUJING_MODE__", self.server.backend.encode("ascii"))
        self.respond(raw, mime=MIME[resource.suffix])

    def _quit(self) -> None:
        header = self.headers.get("X-Local-Stop", "").encode()
        if not secrets.compare_digest(header, self.server.stop_key.encode()):
            return self.respond({}, 403)
        self.respond({"stopping": True})
        Thread(target=self.server.shutdown, daemon=True).start()

    def do_POST(self) -> None:
        if not self.allowed():
            return self.respond({}, 403)
        if self.path == "/internal/quit":
            return self._quit()
        if self.path == "/api/workbook/reload":
            if self.server.database is not None:
                return self.respond({}, 404)
            if (
                self.headers.get("X-Workbook") != "reload"
                or self.headers.get("Transfer-Encoding")
                or self.headers.get("Content-Length", "0") != "0"
            ):
                return self.respond({"error": "只允许重新读取已配置的 Excel。"}, 400)
            try:
                return self.respond(self.server.sync_excel())
            except ValueError as exc:
                return self.respond({"error": str(exc)}, 422)
        if self.path not in ("/api/judge", "/api/tencent"):
            return self.respond({}, 404)
        if self.server.backend == "report":
            return self.respond({"error": "报告模式未启用推理。"}, 503)
        if self.headers.get_content_type() != "application/json":
            return self.respond({"error": "需要 JSON 输入。"}, 415)
        if (
            self.headers.get("Transfer-Encoding")
            or len(self.headers.get_all("Content-Length", [])) != 1
        ):
            return self.respond({"error": "单次请求需要提供消息长度。"}, 400)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= MAX_BODY:
                return self.respond({"error": "提交数据过长或为空。"}, 413)
            body = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(body, dict):
                raise TypeError()
            if self.path == "/api/tencent":
                if set(body) != {"text", "confirm"} or body.get("confirm") is not True:
                    return self.respond({"error": "请明确确认发送本段文本到腾讯云。"}, 400)
                if not self.server.tencent or not self.server.tencent.config.available():
                    return self.respond({"error": "请先配置腾讯云凭据和 SDK。"}, 503)
                return self.respond(self.server.tencent.check(body.get("text")))
            turns = parse(body.get("text"))
            if set(body) != {"text"}:
                return self.respond({"error": "只需提供 text 字段。"}, 400)
            self.respond(self.server.get_session().compare(turns))
        except (TypeError, json.JSONDecodeError, UnicodeError, RecursionError):
            self.respond({"error": "请检查输入格式。"}, 400)
        except ValueError as exc:
            self.respond({"error": str(exc)[:120]}, 400)
        except CloudError as exc:
            self.respond({"error": str(exc)}, 502)
        except TimeoutError:
            self.respond({"error": "正在处理另一条消息，请稍后重试。"}, 429)
        except Exception as exc:
            print("推理失败", type(exc).__name__, file=sys.stderr)
            self.respond({"error": "推理失败，请检查运行环境。"}, 500)


def serve(backend: str, port: int, open_browser: bool = False) -> int:
    """Start one local application. Only reopen an existing instance of the same kind."""
    try:
        server = Server(port, backend)
    except OSError as exc:
        from yujing.web.stop import inspect_server

        running = inspect_server(port)
        if running.get("app") != APP or running.get("backend") != backend:
            raise RuntimeError(f"端口 {port} 已被占用，请使用 --port 指定其他端口。") from exc
        address = f"http://127.0.0.1:{port}/"
        if open_browser:
            webbrowser.open(address)
        print("演示已在运行", address)
        return 0

    with server:
        book = workbook_path()
        if book.is_file():
            try:
                server.sync_excel()
            except ValueError as error:
                print("Excel 同步失败，保留原索引。", error, file=sys.stderr)
        else:
            from yujing.datasets.schema import LOCAL, connect_readonly

            if LOCAL.is_file():
                with contextlib.closing(connect_readonly(LOCAL)) as db:
                    if db.execute("SELECT json_type(payload, '$.workbook') FROM meta").fetchone()[
                        0
                    ]:
                        server.excel_error = "上次使用的 Excel 不在当前路径，请检查本地配置。"
        LOGS.mkdir(exist_ok=True, parents=True)
        stop_file = LOGS / f"local-{server.server_port}.key"
        stop_file.write_text(server.stop_key, encoding="ascii")
        try:
            print(f"语境  {server.url}  [{backend}]  按 Ctrl+C 停止。", flush=True)
            if open_browser:
                webbrowser.open(server.url)
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop_file.unlink(missing_ok=True)
    return 0
