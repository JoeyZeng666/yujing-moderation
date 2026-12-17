"""Reconstruct the published capacity tables without loading a model or message text."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing

from yujing.benchmark.load_test import summarize
from yujing.datasets.schema import connect_readonly
from yujing.files import digest, dump, loads
from yujing.paths import DATA, OUT

TESTS = {
    "cpu-spread": ("4 核 8 GB · 分布在 4 个物理核心", "mixed", "cpu", [1, 2, 4, 8, 16], 4),
    "cpu-compact": ("4 核 8 GB · 共享 2 个物理核心", "mixed", "cpu", [1, 2, 4, 8], 4),
    "gpu": ("RTX 5060 Ti · 8 GB", "mixed", "cuda", [1, 2, 4, 8, 16, 32, 64, 128], 16),
    "gpu-sustained": ("RTX 5060 Ti · 持续压测", "mixed", "cuda", [32], 320),
    "cpu-short": ("4 个独立物理核心 · 合成对话", "synthetic", "cpu", [1, 2, 4, 8], 3),
    "gpu-short": ("RTX 5060 Ti · 合成对话", "synthetic", "cuda", [1, 8, 32, 64], 16),
}
SUMMARY = OUT / "view/deployment.json"
RAW = OUT / "performance"


def check_run(row, levels, repeats):
    samples = row["samples"]
    if Counter(i for i, _, _ in samples) != Counter(dict.fromkeys(range(96), repeats)):
        raise ValueError("压测样本数量或编号不完整。")
    if any(not isinstance(us, int) or us < 1 for _, us, _ in samples):
        raise ValueError("无效的请求耗时。")
    errors = sum(result == "error" for _, _, result in samples)
    mismatches = sum(result not in ("error", levels[i]) for i, _, result in samples)
    if errors or mismatches != row["grade_mismatches"]:
        raise ValueError("请求失败或判定一致性不符。")
    if sum(int(k) * v for k, v in row["batch_histogram"].items()) != len(samples):
        raise ValueError("批处理数量不符。")
    computed = summarize(samples, row["elapsed_s"])
    if any(abs(row[k] - value) > 0.011 for k, value in computed.items()):
        raise ValueError("请求耗时或吞吐量不符。")
    return {k: v for k, v in row.items() if k not in ("samples", "batch_histogram")}


def build():
    report = loads(OUT / "view/competition.json")
    with closing(connect_readonly(DATA / "observations.sqlite3")) as db:
        grades = dict(
            db.execute(
                "SELECT uid, json_extract(payload,'$.after.level') FROM results "
                "WHERE purpose IN ('rank','threshold')"
            )
        )
    tests = {}
    cases = {}
    for key, (title, workload, device, clients, repeats) in TESTS.items():
        path = RAW / f"{key}.json"
        src = loads(path)
        if src["device"] != device or src["workload"] != workload:
            raise ValueError("测试条件不符。")
        if src["model_sha256"] != report["release"]["sha256"]:
            raise ValueError("压测权重与评测权重不同。")
        signature = src["ids"], src["input_sha256"]
        if signature != cases.setdefault(workload, signature) or len(set(src["ids"])) != 96:
            raise ValueError("不同测试使用了不同的输入。")
        if workload == "mixed" and src["input_sha256"] != report["cpu"]["input"]:
            raise ValueError("压测未使用指定的混合验证样本。")
        if device == "cpu" and (src["logical_cpus"], src["process_commit_limit_gib"]) != (4, 8):
            raise ValueError("CPU 资源配置不符合测试要求。")
        if [r["clients"] for r in src["runs"]] != clients:
            raise ValueError("缺少并发测试记录。")
        levels = [grades[k] for k in src["ids"]]
        tests[key] = {
            "title": title,
            "sha256": digest(path),
            "init_s": src["init_and_first_call_s"],
            "lengths": src["char_lengths"],
            "runs": [check_run(r, levels, repeats) for r in src["runs"]],
        }
    return tests


def verify(write=False):
    tests = build()
    if write:
        dump(tests, SUMMARY)
    if loads(SUMMARY) != tests:
        raise ValueError("部署性能表与原始记录不一致。")
    return sum(row["requests"] for t in tests.values() for row in t["runs"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    print(f"已复算 {verify(parser.parse_args().write):,} 次 HTTP 请求。")
