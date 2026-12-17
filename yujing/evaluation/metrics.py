"""Evaluate final-speaker decisions. Groups, not messages, are the unit of a pair."""

import collections
import statistics

from yujing.domain.decisions import label
from yujing.domain.policy import CATS, DISPLAY


def div(a, b):
    return a / b if b else 0.0


def binary(y, p):
    tp = sum(bool(a) and bool(b) for a, b in zip(y, p))
    tn = sum(not a and not b for a, b in zip(y, p))
    fn = sum(bool(a) and not b for a, b in zip(y, p))
    fp = sum(not a and bool(b) for a, b in zip(y, p))
    assert len(y) == len(p) == tp + fp + fn + tn
    return {
        "n": len(y),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": div(tp, tp + fp),
        "recall": div(tp, tp + fn),
        "f1": div(2 * tp, 2 * tp + fp + fn),
        "fpr": div(fp, fp + tn),
        "acc": div(tp + tn, len(y)),
    }


def group_key(r, i):
    return r.get("family", r.get("pair", str(i)))


def ranking(rows, pred):
    """Operating curve, grouped by tied scores. Thresholds here are diagnostic only."""
    groups = collections.defaultdict(list)
    for row, decision in zip(rows, pred):
        if label(row) == "UNKNOWN":
            continue
        score = max(v["risk_score"] for v in decision["categories"].values())
        groups[score].append(bool(row["risks"]))
    positives = sum(sum(v) for v in groups.values())
    negatives = sum(map(len, groups.values())) - positives
    if not positives or not negatives:
        return {}
    targets = (0.8, 0.85, 0.9, 0.95, 1.0)
    hits = {}
    points = [[0.0, 0.0]]
    thresholds = [1.000001]
    tp = fp = area = ap = 0
    for val, ys in sorted(groups.items(), reverse=True):
        new = sum(ys)
        extra = len(ys) - new
        area += (tp + new * 0.5) * extra
        tp += new
        fp += extra
        ap += new * tp / (tp + fp)
        tpr = tp / positives
        fpr = fp / negatives
        points.append([fpr, tpr])
        thresholds.append(val)
        for target_recall in targets:
            key = int(round(target_recall * 100))
            if tpr >= target_recall and str(key) not in hits:
                hits[str(key)] = {
                    "tp": tp,
                    "fp": fp,
                    "fn": positives - tp,
                    "tn": negatives - fp,
                    "recall": tpr,
                    "fpr": fpr,
                    "threshold": val,
                }
    return {
        "roc_auc": area / (positives * negatives),
        "average_precision": ap / positives,
        "points": points,
        "thresholds": thresholds,
        "targets": hits,
    }


def summary(rows, pred):
    assert len(rows) == len(pred) > 0
    y = list(map(label, rows))
    p = [r["overall_level"] for r in pred]
    actual = [bool(r["risks"]) for r in rows]
    flags = [x in ("P0", "P1", "P2") for x in p]
    known = [i for i, t in enumerate(y) if t != "UNKNOWN"]
    risk = binary([actual[i] for i in known], [flags[i] for i in known])
    level = {k: binary([t == k for t in y], [t == k for t in p]) for k in DISPLAY}
    topic, bycat = {}, {}
    for c in CATS:
        topic[c] = binary(
            [c in r["topics"] for r in rows], [x["categories"][c]["related"] for x in pred]
        )
        bycat[c] = binary(
            [c in rows[i]["risks"] for i in known],
            [pred[i]["categories"][c]["level"] is not None for i in known],
        )
    s = collections.defaultdict(list)
    for i, r in enumerate(rows):
        s[group_key(r, i)].append(i)
    pairs = []
    for ids in s.values():
        if len(ids) != 2:
            continue
        a, b = ids
        if rows[a]["turns"][-1] != rows[b]["turns"][-1]:
            continue
        if rows[a]["uncertain"] or rows[b]["uncertain"] or actual[a] == actual[b]:
            continue
        pairs.append(all(actual[i] == flags[i] for i in ids))
    return {
        "n": len(rows),
        "risk": risk,
        "level": level,
        "topic": topic,
        "bycat": bycat,
        "macro_topic": statistics.mean(k["f1"] for k in topic.values()),
        "macro_risk": statistics.mean(k["f1"] for k in bycat.values()),
        "macro_grade": statistics.mean(m["f1"] for m in level.values() if m["tp"] + m["fn"] > 0),
        "grade_ok": sum(a == b for a, b in zip(y, p)),
        "grade_acc": div(sum(a == b for a, b in zip(y, p)), len(y)),
        "exact": div(
            sum(
                a["risks"] == {k: v["level"] for k, v in b["categories"].items() if v["level"]}
                and label(a) == b["overall_level"]
                for a, b in zip(rows, pred)
            ),
            len(y),
        ),
        "pairs": {"n": len(pairs), "correct": sum(pairs), "acc": div(sum(pairs), len(pairs))},
        "confusion": {
            g: {h: sum(a == g and b == h for a, b in zip(y, p)) for h in DISPLAY} for g in DISPLAY
        },
    }


def validation_utility(m):
    return (
        0.25 * m["risk"]["f1"]
        + 0.25 * m["macro_risk"]
        + 0.15 * m["macro_topic"]
        + 0.2 * m["grade_acc"]
        + 0.1 * m["macro_grade"]
        + 0.05 * m["pairs"]["acc"]
    )


def brief(m):
    return " ".join(
        f"{k}={v:.3f}"
        for k, v in [
            ("dev", validation_utility(m)),
            ("F1", m["risk"]["f1"]),
            ("FPR", m["risk"]["fpr"]),
            ("topic", m["macro_topic"]),
            ("category", m["macro_risk"]),
            ("grade", m["grade_acc"]),
            ("paired", m["pairs"]["acc"]),
        ]
    )
