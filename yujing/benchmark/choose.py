"""Freeze the validation winner, software version, decision policy and validation inputs."""

from __future__ import annotations

import argparse
import math
import re

import numpy as np

from yujing.benchmark.dataset import HOME, input_hash
from yujing.benchmark.quality import MANIFEST, training_data
from yujing.benchmark.selection import Selection, outputs, summary_line
from yujing.datasets.schema import compact
from yujing.files import digest, loads
from yujing.paths import ROOT

LOCK = HOME / "final.lock"
LOCK_FILES = (
    "docs/protocol-v2.md",
    "docs/protocol-quality.md",
    "docs/protocol-webcheck.md",
    "yujing/benchmark/metrics.py",
    "yujing/benchmark/choose.py",
    "yujing/benchmark/encoder_files.py",
    "models/sources.json",
    "yujing/benchmark/quality.py",
    "yujing/inference/release.py",
    "yujing/inference/single.py",
    "yujing/benchmark/predict.py",
    "yujing/benchmark/prompts.py",
    "yujing/benchmark/fit_encoder.py",
    "yujing/benchmark/fit_kev.py",
    "yujing/benchmark/pairs.py",
    "yujing/domain/decisions.py",
    "yujing/domain/policy.py",
    "yujing/benchmark/webcheck.py",
    "yujing/benchmark/dataset.py",
    "yujing/benchmark/selection.py",
    "yujing/inference/questions.py",
    "yujing/inference/encoder.py",
    "yujing/inference/kev.py",
    "yujing/domain/text.py",
)


def validation_context(rows, p, threshold):
    from collections import defaultdict

    flags, _, grades = outputs(p, threshold)
    opposing = defaultdict(list)
    severe = missed = correct = 0
    for i, r in enumerate(rows):
        if r["split"] != "dev" or r["grade"] == "UNKNOWN":
            continue
        if r["grade"] == "P0":
            severe += 1
            missed += int(not flags[i])
            correct += int(grades[i] == "P0")
        opposing[r["family"], r["turns"][-1]].append((bool(r["risks"]), bool(flags[i])))
    pairs = [v for v in opposing.values() if len({a for a, _ in v}) == 2]
    return {
        "pairs": len(pairs),
        "both": sum(all(a == b for a, b in v) for v in pairs),
        "p0": severe,
        "p0_correct": correct,
        "p0_missed": missed,
    }


def select(names, freeze=False):
    if LOCK.exists():
        raise ValueError("当前实验已冻结。可运行 verify_lock() 对照文件和参数。")
    if not names or len(set(names)) != len(names):
        raise ValueError("请提供不同实验的名称。")
    train, dev = training_data()
    score = Selection(dev)
    records = []
    for name in names:
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,37}", name):
            raise ValueError("实验名无效。")
        src = HOME / name
        trained = loads(src / "selected.json")
        if (
            digest(src / "model.safetensors") != trained["sha256"]
            or digest(MANIFEST) != trained["manifest"]
        ):
            raise ValueError("权重或筛选记录已变化。")
        if trained["train_input"] != input_hash([x for x in train if x["set"] != "tele"]):
            raise ValueError("正式候选必须使用排除混合通话后的同一批数据。")
        if trained["validation_input"] != score.sha:
            raise ValueError("验证集与训练时不符。")
        with np.load(src / f"val-{trained['epoch']}.npz", allow_pickle=False) as data:
            if str(data["sha"]) != score.sha:
                raise ValueError("验证集顺序不符。")
            p = data["p"]
        history = loads(src / "history.json")
        if (
            len(history) != trained["config"]["epochs"]
            or trained["epoch"] != max(history, key=lambda t: t["rank"]["score"])["epoch"]
        ):
            raise ValueError("候选训练尚未完成或保留的轮次不符。")
        s = score.select(p)
        if not math.isclose(s["rank"]["score"], trained["rank"]["score"], abs_tol=1e-7):
            raise ValueError("选模记录复算不符。")
        # A fixed 5% false-alert target is a separate diagnostic, never picked on a test set.
        mask = (score.group == 0) & np.isin(score.names, ["cold_dev", "swsr"]) & ~score.y
        risk = p[:, :4, 2:].sum(2).max(1)
        cutoff = float(np.quantile(risk[mask], 0.95, method="higher"))
        if cutoff >= 1:
            cutoff = 1.0
        print(summary_line(name, s), "strict cut", round(cutoff, 6))
        records.append(
            {
                "name": name,
                "family": trained["family"],
                "prompt": trained["config"]["prompt"],
                "epoch": trained["epoch"],
                "sha256": trained["sha256"],
                "score": s["rank"]["score"],
                "context": validation_context(dev, p, s["threshold"]),
                "history": [
                    {
                        "epoch": v["epoch"],
                        "threshold": v["threshold"],
                        "rank": v["rank"]["score"],
                        "loss": v["loss"],
                        "seconds": v["seconds"],
                    }
                    for v in history
                ],
                "validation": s["validation"],
                "raw": s["raw"],
                "threshold": s["threshold"],
                "strict": cutoff,
                "n": trained["n"],
                "n_train": trained["rows"],
                "train_input": trained["train_input"],
                "seconds": trained["seconds"],
                "peak_mib": trained["peak_mib"],
                "config": trained["config"],
            }
        )
    records.sort(key=lambda x: -x["score"])
    winner = records[0]
    if freeze:
        pins = {p: digest(ROOT / p) for p in LOCK_FILES}
        lock = {
            "selected": winner,
            "candidates": records,
            "manifest": digest(MANIFEST),
            "validation_input": score.sha,
            "rule": s["rule"],
            "validation_scores": {
                "before": digest(HOME / "prompt" / "before-short.npz"),
                "after": digest(HOME / winner["name"] / f"val-{winner['epoch']}.npz"),
            },
            "files": pins,
        }
        with LOCK.open("x", encoding="utf8") as f:
            f.write(compact(lock))
        print("冻结选模", winner["name"], digest(LOCK))
    return winner


def verify_lock():
    lock = loads(LOCK)
    if digest(MANIFEST) != lock["manifest"] or any(
        digest(ROOT / k) != v for k, v in lock["files"].items()
    ):
        raise ValueError("验收前冻结的代码、方案或清单不符。")
    winner = lock["selected"]
    if digest(HOME / winner["name"] / "model.safetensors") != winner["sha256"]:
        raise ValueError("验收权重已变化。")
    return lock


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("runs", nargs="+")
    cli.add_argument("--freeze", action="store_true")
    opts = cli.parse_args()
    select(opts.runs, opts.freeze)
