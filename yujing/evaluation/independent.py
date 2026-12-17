"""Frozen paired robustness analysis and independent, label-specific evaluation on public real texts."""

import random
from collections import Counter, defaultdict

from yujing.domain.decisions import label
from yujing.domain.policy import CATS
from yujing.evaluation.metrics import binary, div


def risk(p):
    return p["overall_level"].startswith("P")


def cat(p, k):
    return p["categories"][k]["level"] is not None


def score_variant(rows, packet):
    ids = [i for i, r in enumerate(rows) if r["form"] == "clean"]
    if not (
        len(ids) == 200
        and len(rows) == 400
        and all(
            rows[i + 1]["family"] == rows[i]["family"] and rows[i + 1]["form"] == "changed"
            for i in ids
        )
    ):
        raise ValueError("改写对照必须为 200 组相邻的原句和变体。")

    def compare(ii, flags, stage):
        gold = [bool(rows[i]["risks"]) for i in ii]
        a, b = ([flags[i + d] for i in ii] for d in (0, 1))
        out = {
            "clean": binary(gold, a),
            "changed": binary(gold, b),
            "both": sum(x == y == z for x, y, z in zip(gold, a, b)),
            "flip": sum(x != y for x, y in zip(a, b)),
            "lost": sum(bool(x and y and not z) for x, y, z in zip(gold, a, b)),
            "recovered": sum(bool(x and not y and z) for x, y, z in zip(gold, a, b)),
            "new_fp": sum(bool(not x and not y and z) for x, y, z in zip(gold, a, b)),
            "resolved_fp": sum(bool(not x and y and not z) for x, y, z in zip(gold, a, b)),
        }
        for d, name in enumerate(("clean", "changed")):
            target = [i + d for i in ii]
            gold_pos = [i for i in target if rows[i]["risks"]]
            out[name].update(
                grade_ok=sum(label(rows[i]) == packet[stage][i]["overall_level"] for i in target),
                category_tp=sum(
                    all(cat(packet[stage][i], c) for c in rows[i]["risks"]) for i in gold_pos
                ),
                p0_correct=sum(
                    label(rows[i]) == packet[stage][i]["overall_level"] == "P0" for i in target
                ),
                p0_total=sum(label(rows[i]) == "P0" for i in target),
            )
        return out

    result = {
        "groups": len(ids),
        "methods": {},
        "categories": {},
        "total": {},
        "dictionary": 25369,  # Historical word-list size, included for audit parity.
    }
    flags = {s: list(map(risk, v)) for s, v in packet.items()}

    def analyse(sample):
        return {stage: compare(sample, vals, stage) for stage, vals in flags.items()}

    result["total"] = analyse(ids)
    for m in dict.fromkeys(r["method"] for r in rows):
        result["methods"][m] = analyse([i for i in ids if rows[i]["method"] == m])
    for c in CATS:
        ii = [i for i in ids if c in rows[i]["risks"]]
        if not ii:
            continue
        result["categories"][c] = {}
        for stage, pp in packet.items():
            a, b = ([cat(pp[i + d], c) for i in ii] for d in (0, 1))
            result["categories"][c][stage] = {
                "n": len(ii),
                "clean": sum(a),
                "changed": sum(b),
                "lost": sum(x and not y for x, y in zip(a, b)),
            }
    return result


def sccd_ci(rows, pos, packet, rep=2500):
    groups = defaultdict(list)
    for i in pos:
        groups[rows[i]["cluster"]].append(i)

    def conf(ix, stage):
        r = binary(
            [rows[i]["expected_risk"] for i in ix], [cat(packet[stage][i], "骚扰") for i in ix]
        )
        return r["tp"], r["fn"], r["fp"], r["tn"]

    def get_stats(data):
        tp, fn, fp, tn = map(sum, zip(*data))
        return [div(2 * tp, 2 * tp + fp + fn), div(tp, tp + fn), div(fp, fp + tn)]

    rng = random.Random(35291)
    counts = {k: [conf(g, k) for g in groups.values()] for k in packet}
    vals = defaultdict(list)
    for _ in range(rep):
        idx = rng.choices(range(len(groups)), k=len(groups))
        sample = {k: get_stats([d[i] for i in idx]) for k, d in counts.items()}
        for k, v in sample.items():
            vals[k].append(v)
        for k in packet:
            if k == "enhanced":
                continue
            vals["enhanced_minus_" + k].append(
                [a - b for a, b in zip(sample["enhanced"], sample[k])]
            )
    return {
        "clusters": len(groups),
        "iterations": rep,
        "seed": 35291,
        "ci95": {
            k: {
                metric: [sorted(a)[int(0.025 * rep)], sorted(a)[int(0.975 * rep)]]
                for metric, a in zip(["f1", "recall", "fpr"], zip(*v))
            }
            for k, v in vals.items()
        },
    }


def score_public(rows, packet):
    ids = [i for i, r in enumerate(rows) if r["source"] == "SCCD"]
    if len(ids) != 600:
        raise ValueError("微博记录数与冻结清单不一致。")

    def calc(ii):
        bucket = {}
        for stage, pp in packet.items():
            bucket[stage] = {
                "n": len(ii),
                "flags": sum(cat(pp[i], rows[i]["category"]) for i in ii),
                "related": sum(pp[i]["categories"][rows[i]["category"]]["related"] for i in ii),
                "any": sum(risk(pp[i]) for i in ii),
                "levels": dict(Counter(pp[i]["overall_level"] for i in ii)),
            }
        return bucket

    subgroups = {
        k: calc([i for i, r in enumerate(rows) if r["bucket"] == k])
        for k in dict.fromkeys(r["bucket"] for r in rows)
    }
    subgroups["诈骗合计"] = calc(
        [i for i, r in enumerate(rows) if r["category"] == "诈骗" and r["expected_risk"]]
    )
    result = {
        "n": len(rows),
        "buckets": subgroups,
        "sccd": {},
        "uncertainty": sccd_ci(rows, ids, packet),
    }
    for stage, pp in packet.items():
        y = [rows[i]["expected_risk"] for i in ids]
        result["sccd"][stage] = binary(y, [cat(pp[i], "骚扰") for i in ids])
        result["sccd"][stage]["any"] = binary(y, [risk(pp[i]) for i in ids])
    return result
