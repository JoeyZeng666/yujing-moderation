"""Decision rule shared by the live application and offline evaluation."""

from dataclasses import dataclass

import numpy as np

from .common import GRADES

LEVELS = np.array((*GRADES, "UNKNOWN"))


@dataclass(frozen=True)
class Decisions:
    flags: np.ndarray
    hits: np.ndarray
    grade: np.ndarray
    levels: np.ndarray
    scores: np.ndarray


def check_scores(p, n):
    if p.shape != (n, 5, 5) or not np.isfinite(p).all() or np.any(p < 0):
        raise ValueError("分值数量或取值不合法。")
    if not np.allclose(p.sum(2), 1, atol=1e-4):
        raise ValueError("每个问题的候选分数之和应为 1。")


def decisions(p, threshold):
    if not 0 < threshold < 1:
        raise ValueError("风险阈值超出范围。")
    scores = p[:, :4, 2:].sum(2)
    hits = scores >= threshold
    flags = hits.any(1)
    levels = np.where(hits, 2 + p[:, :4, 2:].argmax(2), 0)
    grade = LEVELS[np.where(flags, levels.max(1), np.where(p[:, 4, 1] >= 0.5, 5, 0))]
    return Decisions(flags, hits, grade, levels, scores)


def ratio(num, den):
    return float(num / den) if den else None


def binary(y, pred):
    y, pred = np.asarray(y, dtype=bool), np.asarray(pred, dtype=bool)
    if y.shape != pred.shape or y.ndim != 1:
        raise ValueError("标签与判断未一一对应。")
    tp = int(np.count_nonzero(y & pred))
    tn = int(np.count_nonzero(~y & ~pred))
    fp = int(pred.sum()) - tp
    fn = int(y.sum()) - tp
    return {
        "n": len(y),
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "accuracy": ratio(tp + tn, len(y)),
        "precision": ratio(tp, tp + fp),
        "recall": ratio(tp, tp + fn),
        "fpr": ratio(fp, fp + tn),
        "f1": ratio(2 * tp, 2 * tp + fp + fn),
        "balanced": (tp / (tp + fn) + tn / (tn + fp)) / 2 if (tp + fn) and (tn + fp) else None,
    }


def bands(y, pred):
    """True and predicted grades in order P0, P1, other. Unknown truth is excluded."""
    y, pred = np.asarray(y), np.asarray(pred)
    if y.shape != pred.shape or y.ndim != 1 or np.any(y == "UNKNOWN"):
        raise ValueError("分级统计要求一一对应的已知参考等级。")

    def ids(arr):
        return np.select([arr == "P0", arr == "P1"], [0, 1], default=2)

    m = np.bincount(3 * ids(y) + ids(pred), minlength=9).reshape(3, 3)
    f1 = 2 * np.diag(m) / np.maximum(m.sum(0) + m.sum(1), 1)
    return {
        "n": len(y),
        "labels": ["P0", "P1", "other"],
        "matrix": m.tolist(),
        "accuracy": ratio(m.trace(), len(y)),
        "macro_f1": float(f1.mean()),
    }
