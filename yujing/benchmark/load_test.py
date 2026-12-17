"""Closed-loop HTTP load test, with a separate local client and one model process."""

from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import os
import random
import sqlite3
import statistics
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from time import perf_counter

from yujing.benchmark.dataset import content, input_hash, read
from yujing.datasets.schema import SHARE
from yujing.paths import DATA


def select_cases(workload):
    if workload == "mixed":
        from yujing.benchmark.cpu_check import subset

        return subset()
    rows = read("dev", SHARE)
    return random.Random(923).sample(rows, 96)


def snapshot(server):
    import psutil
    import torch

    mem = psutil.Process().memory_info()
    stats = {
        "working_set_mib": round(mem.rss / 2**20),
        "peak_working_set_mib": round(mem.peak_wset / 2**20) if hasattr(mem, "peak_wset") else None,
        "peak_commit_mib": round(mem.peak_pagefile / 2**20)
        if hasattr(mem, "peak_pagefile")
        else None,
    }
    if server.predictor.model.device == "cuda":
        stats["gpu_max_reserved_mib"] = round(torch.cuda.max_memory_reserved() / 2**20)
        stats["gpu_max_allocated_mib"] = round(torch.cuda.max_memory_allocated() / 2**20)
    return stats


def run_server(conn, args):
    from yujing.benchmark.limits import apply_limits
    from yujing.inference.service import start

    limits = apply_limits(args.threads, args.placement, args.memory_gib)
    os.environ.update(OMP_NUM_THREADS=str(args.threads), MKL_NUM_THREADS=str(args.threads))
    server, init = start(args.device, args.threads, args.batch, 0)
    import torch
    import transformers

    model = server.predictor.model
    details = {
        **limits,
        "init_and_first_call_s": init,
        "device": args.device,
        "torch": str(torch.__version__),
        "transformers": transformers.__version__,
        "model_sha256": model.info["sha256"],
        "threads": torch.get_num_threads(),
        "max_batch": args.batch,
        "precision": "BF16 autocast" if args.device == "cuda" else "FP32",
    }
    if args.device == "cuda":
        details["gpu"] = torch.cuda.get_device_name()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn.send((server.server_port, details))
        while (command := conn.recv()) != "stop":
            if command == "reset":
                server.predictor.batches.clear()
                conn.send(None)
            elif command == "snapshot":
                conn.send({**snapshot(server), "batch_histogram": dict(server.predictor.batches)})
    except EOFError:
        pass
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        server.predictor.close()


def percentile(values, fraction):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


def summarize(rows, elapsed):
    times = [us / 1000 for _, us, result in rows if result != "error"]
    return {
        "requests": len(rows),
        "errors": len(rows) - len(times),
        "elapsed_s": round(elapsed, 6),
        "rps": round(len(times) / elapsed, 2),
        "median_ms": round(statistics.median(times), 2) if times else None,
        "p95_ms": round(percentile(times, 0.95), 2) if times else None,
        "p99_ms": round(percentile(times, 0.99), 2) if times else None,
    }


def predict(client, body):
    client.request("POST", "/predict", body, {"Content-Type": "application/json"})
    response = client.getresponse()
    obj = json.loads(response.read())
    if response.status != 200 or len(obj["categories"]) != 4:
        raise ValueError("Invalid response")
    return obj["overall_level"]


def measure(port, conn, concurrency, cases, repeats, levels):
    bodies = [json.dumps({"text": content(r["turns"])}, ensure_ascii=False).encode() for r in cases]
    schedule = list(range(len(cases))) * repeats
    random.Random(456).shuffle(schedule)
    indices = iter(schedule)
    ready = threading.Barrier(concurrency + 1, timeout=120)
    begin = threading.Event()

    def client_job(index):
        data = []
        with closing(HTTPConnection("127.0.0.1", port, timeout=35)) as client:
            try:
                predict(client, bodies[index % len(bodies)])
            except Exception:
                ready.abort()
                raise
            ready.wait()
            if not begin.wait(120):
                raise TimeoutError("Load test did not start")
            for i in indices:
                start = perf_counter()
                try:
                    level = predict(client, bodies[i])
                except (OSError, ValueError, KeyError):
                    client.close()
                    level = "error"
                data.append((i, round((perf_counter() - start) * 1e6), level))
        return data

    with ThreadPoolExecutor(max_workers=concurrency) as clients:
        jobs = [clients.submit(client_job, i) for i in range(concurrency)]
        ready.wait()
        conn.send("reset")
        conn.recv()
        start = perf_counter()
        begin.set()
        rows = [row for job in jobs for row in job.result()]
        elapsed = perf_counter() - start
    if Counter(i for i, _, _ in rows) != Counter(schedule):
        raise RuntimeError("Incomplete workload")
    conn.send("snapshot")
    record = {
        "clients": concurrency,
        **summarize(rows, elapsed),
        **conn.recv(),
        "grade_mismatches": sum(level != "error" and level != levels[i] for i, _, level in rows),
    }
    print(json.dumps(record), flush=True)
    return {**record, "samples": rows}


def run(args):
    cases = select_cases(args.workload)
    url = (DATA / "observations.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(url, uri=True)) as db:
        answers = dict(db.execute("SELECT uid, json_extract(payload,'$.after.level') FROM results"))
    levels = [answers[r["id"]] for r in cases]
    lengths = [len(content(r["turns"])) for r in cases]
    ctx = mp.get_context("spawn")
    conn, child = ctx.Pipe()
    worker = ctx.Process(target=run_server, args=(child, args))
    worker.start()
    child.close()
    try:
        if not conn.poll(180):
            raise TimeoutError("Model failed to start")
        port, details = conn.recv()
        info = {
            **details,
            "workload": args.workload,
            "input_sha256": input_hash(cases),
            "char_lengths": {"median": statistics.median(lengths), "max": max(lengths)},
            "ids": [r["id"] for r in cases],
            "sample_columns": ["id_index", "latency_us", "predicted_grade"],
            "runs": [],
        }
        print({k: v for k, v in info.items() if k != "ids"}, flush=True)
        for concurrency in args.clients:
            record = measure(port, conn, concurrency, cases, args.repeats, levels)
            info["runs"].append(record)
            args.output.parent.mkdir(exist_ok=True, parents=True)
            args.output.write_text(json.dumps(info, ensure_ascii=False) + "\n", encoding="utf-8")
        conn.send("stop")
    finally:
        conn.close()
        worker.join(timeout=15)
        if worker.is_alive():
            worker.terminate()
            worker.join()
    if worker.exitcode or any(row["errors"] for row in info["runs"]):
        raise RuntimeError("Benchmark errors. Inspect the report.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cpu")
    parser.add_argument("--batch", type=int)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--clients", nargs="+", type=int, default=[1, 2, 4, 8])
    parser.add_argument("--repeats", type=int, default=3, help="cycles of 96 requests per level")
    parser.add_argument("--placement", choices=("none", "spread", "compact"), default="none")
    parser.add_argument("--memory-gib", type=int, default=0, help="Windows process commit cap")
    parser.add_argument("--workload", choices=("synthetic", "mixed"), default="synthetic")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= min(args.clients) <= max(args.clients) <= 128 or args.repeats < 1:
        parser.error("Use 1..128 clients and at least one repeat")
    if args.memory_gib < 0 or args.threads < 1:
        parser.error("Invalid memory or thread settings")
    if args.batch is None:
        args.batch = 32 if args.device == "cuda" else 1
    run(args)


if __name__ == "__main__":
    main()
