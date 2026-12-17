"""Loopback HTTP service for the selected model. No cloud calls or request logging."""

from __future__ import annotations

import argparse
import json
import os
import queue
import threading
from collections import Counter
from concurrent.futures import Future
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import perf_counter

from yujing.domain.text import parse
from yujing.inference.release import decision, display_name

MAX_BODY = 16_384


class Predictor:
    """One model owner drains already waiting requests, with no batch timer."""

    def __init__(self, model, batch_size: int):
        if not 1 <= batch_size <= 64:
            raise ValueError("batch_size must be 1..64")
        self.model = model
        self.batch_size = batch_size
        self.batches = Counter()
        self.pending = queue.Queue(maxsize=128)
        self.thread = threading.Thread(target=self._work, daemon=True)
        self.thread.start()

    def submit(self, text: str):
        future = Future()
        self.pending.put_nowait((parse(text), future))
        return future

    def close(self):
        self.pending.put(None)
        self.thread.join()

    def _work(self):
        import torch

        from yujing.inference.encoder import collate, decode

        device = self.model.device
        info = self.model.info
        name = display_name(info["family"])
        # Model parameters never change. Keep the autocast cache on the inference thread.
        with torch.no_grad(), torch.autocast(device, torch.bfloat16, enabled=device == "cuda"):
            while (item := self.pending.get()) is not None:
                group = [item]
                stop = False
                while len(group) < self.batch_size:
                    try:
                        extra = self.pending.get_nowait()
                    except queue.Empty:
                        break
                    if extra is None:
                        stop = True
                        break
                    group.append(extra)
                jobs, encoded = [], []
                for turns, future in group:
                    try:
                        encoded.append(self.model.tok(turns))
                    except Exception as exc:
                        future.set_exception(exc)
                    else:
                        jobs.append((turns, future))
                if jobs:
                    try:
                        logits = self.model.encoder(*collate(encoded, device))
                        with torch.autocast(device, enabled=False):
                            probs = decode(logits).tolist()
                        results = [
                            decision(p, turns, info["threshold"], name)
                            for p, (turns, _) in zip(probs, jobs, strict=True)
                        ]
                    except Exception as exc:
                        for _, future in jobs:
                            future.set_exception(exc)
                    else:
                        self.batches[len(jobs)] += 1
                        for result, (_, future) in zip(results, jobs, strict=True):
                            future.set_result(result)
                if stop:
                    break


class Service(ThreadingHTTPServer):
    request_queue_size = 128
    daemon_threads = True

    def __init__(self, port, predictor):
        self.predictor = predictor
        super().__init__(("127.0.0.1", port), Handler)

    def handle_error(self, request, client_address):
        # Never put chat text or client addresses into logs.
        pass


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 30

    def log_message(self, *args):
        pass

    def reply(self, status, obj):
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        if status != 200:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        port = self.server.server_port
        host = self.headers.get("Host")
        if host not in {f"127.0.0.1:{port}", f"localhost:{port}"} or "Origin" in self.headers:
            return self.reply(403, {"error": "仅接受本地 API 客户端"})
        if self.path != "/predict":
            return self.reply(404, {"error": "未知路径"})
        if self.headers.get_content_type() != "application/json":
            return self.reply(415, {"error": "需要 application/json"})
        try:
            fields = self.headers.get_all("Content-Length") or []
            if len(fields) != 1 or "Transfer-Encoding" in self.headers:
                raise ValueError
            length = int(fields[0])
            if not 0 < length <= MAX_BODY:
                return self.reply(413, {"error": "正文大小无效"})
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(payload, dict) or set(payload) != {"text"}:
                raise ValueError
            future = self.server.predictor.submit(payload["text"])
            result = future.result(timeout=25)
        except (ValueError, RecursionError):
            return self.reply(400, {"error": "请提交一句话或一段带发言人的完整对话"})
        except (queue.Full, TimeoutError):
            return self.reply(503, {"error": "服务繁忙"})
        except Exception:
            return self.reply(500, {"error": "推理失败"})
        self.reply(200, result)


def start(device, threads, batch, port):
    from yujing.inference.single import LocalEncoder

    start_time = perf_counter()
    model = LocalEncoder(device, threads=threads)
    predictor = Predictor(model, batch)
    server = Service(port, predictor)
    predictor.submit("你好，明天见。").result(timeout=60)
    return server, round(perf_counter() - start_time, 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--batch", type=int)
    parser.add_argument("--port", type=int, default=8768)
    args = parser.parse_args()
    batch = args.batch if args.batch is not None else (32 if args.device == "cuda" else 1)
    if args.threads < 1:
        parser.error("--threads must be positive")
    os.environ.setdefault("OMP_NUM_THREADS", str(args.threads))
    os.environ.setdefault("MKL_NUM_THREADS", str(args.threads))
    server, _ = start(args.device, args.threads, batch, args.port)
    with server:
        print(f"POST http://127.0.0.1:{server.server_port}/predict", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.predictor.close()


if __name__ == "__main__":
    main()
