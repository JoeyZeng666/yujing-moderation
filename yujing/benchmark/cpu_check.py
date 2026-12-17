"""Serial, single-model CPU check on a deterministic validation-only sample."""

from __future__ import annotations

import random
import statistics
import time

from yujing.benchmark.dataset import HOME, content, input_hash, read
from yujing.files import digest, dump, loads
from yujing.inference.single import LocalEncoder


def subset():
    rows = [r for split in ("nextdev", "dev") for r in read(split) if r["set"] != "tele"]
    rng = random.Random(923)
    cases = []
    for name in ("cold_dev", "swsr", "dev"):
        cases.extend(rng.sample([r for r in rows if r["set"] == name], 32))
    rng.shuffle(cases)
    return cases


def measure():
    import psutil

    p = psutil.Process()
    chosen = p.cpu_affinity()[::2][:4]
    p.cpu_affinity(chosen)
    cases = subset()
    start = time.perf_counter()
    model = LocalEncoder("cpu", threads=len(chosen))
    load = round(time.perf_counter() - start, 3)
    for r in cases[:5]:
        model(content(r["turns"]))
    data = []
    for r in cases:
        text = content(r["turns"])
        start = time.perf_counter()
        out = model(text)
        ms = (time.perf_counter() - start) * 1000
        if len(out["categories"]) != 4:
            raise ValueError("缺少分类。")
        data.append((r["id"], r["set"], ms, out["overall_level"]))
    info = p.memory_info()
    rec = {
        "cpu_threads": len(chosen),
        "device": "cpu_fp32",
        "load_s": load,
        "working_set_mib": round(info.rss / 2**20),
        "peak_ws_mib": round(getattr(info, "peak_wset", info.rss) / 2**20),
        "peak_commit_mib": round(info.peak_pagefile / 2**20)
        if hasattr(info, "peak_pagefile")
        else None,
        "groups": time_groups(data),
    }
    dump(rec, HOME / "cpu-smoke.json")
    dump(data, HOME / "cpu-check.json")
    return rec


def time_groups(data):
    stats = {}
    for group in ("all", "cold_dev", "swsr", "dev"):
        times = sorted(x[2] for x in data if group == "all" or x[1] == group)
        stats[group] = {
            "n": len(times),
            "median_ms": round(statistics.median(times), 1),
            "p95_ms": round(times[int(len(times) * 0.95)], 1),
        }
    return stats


def verify_cpu(splits):
    if not (HOME / "cpu-smoke.json").is_file():
        return None
    readings = loads(HOME / "cpu-check.json")
    info = loads(HOME / "cpu-smoke.json")
    cases = subset()
    if [r["id"] for r in cases] != [x[0] for x in readings] or info["groups"] != time_groups(
        readings
    ):
        raise ValueError("CPU 实测输入或统计不符。")
    labels = {r["id"]: r["after"]["level"] for s in ("nextdev", "dev") for r in splits[s]}
    return {
        **info,
        "agree": sum(labels[k] == g for k, _, _, g in readings),
        "input": input_hash(cases),
        "sample_sha": digest(HOME / "cpu-check.json"),
    }


if __name__ == "__main__":
    print(measure())
