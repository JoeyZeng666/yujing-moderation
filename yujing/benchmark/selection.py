"""Validation-only threshold fitting and model selection. Inputs are probabilities."""

from __future__ import annotations

import hashlib

import numpy as np

from yujing.benchmark.dataset import HOME, input_hash
from yujing.domain.decisions import label
from yujing.domain.policy import CATS, GRADES
from yujing.files import dump

PUBLIC = ("cold_dev", "swsr", "tele")
RANKED = ("cold_dev", "swsr")
WINDOW = np.round(np.arange(0.2, 0.801, 0.025), 4)
RULE = "dev-family-v2: 55% COLD and SWSR mean balanced accuracy + 20% social macro F1 + 15% social exact grade + 10% minimum source specificity"


def safe(a, b):
    return float(a / b) if b else 0.0


def binary(y, p):
    y, p = np.asarray(y, dtype=bool), np.asarray(p, dtype=bool)
    if y.shape != p.shape or y.ndim != 1:
        raise ValueError("结果和标签必须逐条对应。")
    tp = int(np.count_nonzero(y & p))
    tn = int(np.count_nonzero(~y & ~p))
    fp = int(p.sum()) - tp
    fn = int(y.sum()) - tp
    return {
        "n": len(y),
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "accuracy": safe(tp + tn, len(y)),
        "precision": safe(tp, tp + fp),
        "recall": safe(tp, tp + fn),
        "f1": safe(2 * tp, 2 * tp + fp + fn),
        "fpr": safe(fp, fp + tn),
        "balanced": (safe(tp, tp + fn) + safe(tn, tn + fp)) / 2,
    }


def adjust(values, threshold):
    """Apply an odds intercept, preserving the ratio of the three severity scores."""
    p = np.array(values, dtype=np.float64, copy=True)
    if p.ndim != 3 or p.shape[1:] != (5, 5) or not np.isfinite(p).all():
        raise ValueError("无效概率矩阵。")
    if not np.allclose(p.sum(2), 1, atol=1e-4) or np.any(p < 0):
        raise ValueError("检测到异常概率。")
    p[:, :4, 2:] *= (1 - threshold) / threshold
    p[:, :4, :] /= p[:, :4, :].sum(-1, keepdims=True)
    return p


def outputs(p, threshold=0.5):
    risk = p[:, :4, 2:].sum(2)
    hits = risk >= threshold
    flags = hits.any(1)
    levels = np.where(hits, 2 + p[:, :4, 2:].argmax(2), 0)
    grade = np.array(GRADES + ("UNKNOWN",))[
        np.where(flags, levels.max(1), np.where(p[:, 4, 1] >= 0.5, 5, 0))
    ]
    return flags, hits, grade


def fold(family):
    return int(hashlib.sha256(("validation-v2:" + family).encode()).hexdigest()[:8], 16) % 3


class Selection:
    def __init__(self, rows):
        if {x["split"] for x in rows} != {"nextdev", "dev"}:
            raise ValueError("只能在两个验证分区选模。")
        self.names = np.array([x["set"] for x in rows])
        self.group = np.array([fold(x["family"]) for x in rows])
        self.y = np.array(
            [x["truth"] if x["set"] in PUBLIC else bool(x["risks"]) for x in rows], dtype=bool
        )
        self.known = np.array(
            [not (x.get("uncertain") and not x.get("risks")) for x in rows], dtype=bool
        )
        self.risk = np.array([[c in x["risks"] for c in CATS] for x in rows])
        self.grade = np.array([label(x) if x["set"] == "dev" else "PARTIAL" for x in rows])
        self.sha = input_hash(rows)

    def metric(self, p, threshold=0.5, *, mode="all"):
        use = {"all": self.group >= 0, "fit": self.group == 0, "rank": self.group != 0}[mode]
        flags, hits, grade = outputs(p, threshold)
        data = {}
        for part in PUBLIC:
            selection = use & (self.names == part)
            data[part] = binary(self.y[selection], flags[selection])
        data["public"] = binary(
            self.y[use & (self.names != "dev")], flags[use & (self.names != "dev")]
        )
        src = use & (self.names == "dev")
        known = src & self.known
        social = binary(self.y[known], flags[known])
        social["grade_acc"] = float(np.mean(grade[src] == self.grade[src]))
        details = {c: binary(self.risk[known, i], hits[known, i]) for i, c in enumerate(CATS)}
        social["macro_f1"] = float(np.mean([d["f1"] for d in details.values()]))
        data["social"] = social
        data["classes"] = details
        data["score"] = (
            0.55 * sum(data[part]["balanced"] for part in RANKED) / len(RANKED)
            + 0.2 * social["macro_f1"]
            + 0.15 * social["grade_acc"]
            + 0.1 * min(1 - data[part]["fpr"] for part in RANKED)
        )
        return data

    def select(self, p):
        options = [
            (self.metric(p, float(t), mode="fit")["score"], -abs(0.5 - t), t) for t in WINDOW
        ]
        threshold = float(max(options)[-1])
        return {
            "rule": RULE,
            "threshold": threshold,
            "sha": self.sha,
            "raw": self.metric(p),
            "rank": self.metric(p, threshold, mode="rank"),
            "fit": self.metric(p, threshold, mode="fit"),
            "validation": self.metric(p, threshold),
        }


def summary_line(name, s):
    d = s["validation"]

    def fmt(k):
        x = d[k]
        return f"{k} {x['accuracy']:.3f}/{x['f1']:.3f}({x['fp']},{x['fn']})"

    return (
        f"{name} rank={s['rank']['score']:.5f} cut={s['threshold']:.3f} "
        + " ".join(map(fmt, ("public", *PUBLIC, "social")))
        + f" grades={d['social']['grade_acc']:.3f}"
    )


def compare_prompts():
    from yujing.benchmark.quality import training_data

    _, dev = training_data()
    score = Selection(dev)
    records = {}
    for path in sorted((HOME / "prompt").glob("*.npz")):
        with np.load(path, allow_pickle=False) as blob:
            if str(blob["sha"]) != score.sha:
                raise ValueError("提示词样本错位。")
            summary = score.select(blob["p"])
            print(summary_line(path.stem, summary))
            records[path.stem] = summary
    dump(records, HOME / "prompts.json")


if __name__ == "__main__":
    compare_prompts()
