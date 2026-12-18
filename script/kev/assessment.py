"""Paired comparisons. Keep public, synthetic, one-sided and diagnostic evidence separate."""

from collections import defaultdict

import numpy as np

from .common import CATS, RISK, STAGES
from .metrics import bands, binary

CLOUD = {"Block": "P0", "Review": "P1", "Pass": "NONE"}


def uncertainty(rows, truth, before, after, *, draws=6000):
    """Resample whole source families within each subset using identical draws for both stages."""
    groups = defaultdict(dict)
    for row, y, b, a in zip(rows, truth, before, after, strict=True):
        sums = groups[row.key].setdefault(row.family, np.zeros(4, dtype=np.int64))
        # positives, negatives, change in correct positives, change in correct negatives
        k = int(not y)
        sums[k] += 1
        sums[k + 2] += int(a == y) - int(b == y)
    rng = np.random.default_rng(1729)
    samples = np.zeros((draws, 4), dtype=np.int64)
    for stratum in groups.values():
        values = np.array(list(stratum.values()))
        for start in range(0, draws, 200):
            ix = rng.integers(0, len(values), (min(draws - start, 200), len(values)))
            samples[start : start + 200] += values[ix].sum(1)
    good = samples[(samples[:, :2] > 0).all(1)]
    delta = samples[:, 2:].sum(1) / samples[:, :2].sum(1)
    balanced = (good[:, 2:] / good[:, :2]).mean(1)
    return {
        "draws": draws,
        "groups": sum(map(len, groups.values())),
        "corrected": int(np.sum((before != truth) & (after == truth))),
        "introduced": int(np.sum((before == truth) & (after != truth))),
        "accuracy95": np.quantile(delta, [0.025, 0.975]).tolist(),
        "balanced95": np.quantile(balanced, [0.025, 0.975]).tolist(),
    }


def ranking(truth, scores):
    """Threshold-free metrics. Resolve ties as a single group."""
    y = np.asarray(truth, dtype=int)
    order = np.argsort(-scores, kind="stable")
    ends = np.r_[np.flatnonzero(np.diff(scores[order])), len(y) - 1]
    tp = np.cumsum(y[order])[ends]
    fp = ends + 1 - tp
    recall = tp / y.sum()
    precision = tp / (ends + 1)
    ap = np.sum(precision * np.diff(recall, prepend=0))
    auc = np.sum(np.diff(fp, prepend=0) * (recall + np.r_[0, recall[:-1]]) / 2) / fp[-1]
    return {"ap": float(ap), "auc": float(auc)}


def report(rows, outputs, cloud):
    def indices(*uses):
        return np.array([i for i, r in enumerate(rows) if r.use in uses], dtype=int)

    def compare(ix, kind="any", *, ci=False, category=None):
        if any(rows[i].gold is None for i in ix):
            raise ValueError("二分类评估需要已知真值。")
        truth = np.array([rows[i].gold for i in ix])
        values = {}
        if kind != "any":
            cats = np.array([rows[i].category if category is None else category for i in ix])
            if any(c is None for c in cats):
                raise ValueError("缺少单项标注。")
        for name, result in outputs.items():
            if kind == "any":
                values[name] = result.flags[ix]
            elif kind == "high":
                values[name] = result.levels[ix, cats] >= 3
            else:
                values[name] = result.hits[ix, cats]
        part = {"n": len(ix), **{s: binary(truth, values[s]) for s in STAGES}}
        if ci:
            part["paired"] = uncertainty(
                [rows[i] for i in ix], truth, values["before"], values["after"]
            )
        return part

    def graded(ix, pilot=False):
        all_y = [cloud[rows[i].uid]["pilot"] if pilot else rows[i].grade for i in ix]
        known = [j for j, y in enumerate(all_y) if y != "UNKNOWN"]
        y = np.array(all_y)[known]
        pred = {s: o.grade[ix[known]] for s, o in outputs.items()}
        pred["tencent"] = np.array([CLOUD[cloud[rows[i].uid]["suggestion"]] for i in ix[known]])
        results = {"n": len(y), "unknown": len(ix) - len(y)}
        for name, p in pred.items():
            results[name] = {
                **bands(y, p),
                "high": binary(np.isin(y, ["P0", "P1"]), np.isin(p, ["P0", "P1"])),
            }
        return results

    chain = indices("真实多轮回复")
    fresh = np.concatenate((indices("新增评论"), indices("新增网页")))
    synth = indices("合成分级")
    variant = indices("变体改写")
    harm = indices("历史诊断")
    pilot = np.array([i for i, r in enumerate(rows) if cloud.get(r.uid, {}).get("pilot")])
    result = {
        "chain": compare(chain, "target", ci=True),
        "chain_high": compare(chain, "high"),
        "fresh": compare(fresh, ci=True),
        "fresh_target": compare(fresh, "target"),
        "comments": compare(indices("新增评论")),
        "web": compare(indices("新增网页")),
        "historical": compare(indices("历史主测试")),
        "old_thread": compare(indices("历史微博互动")),
        "sms": compare(indices("新增诈骗短信"), "target"),
        "old_sms": compare(indices("历史诈骗短信"), "target"),
        "graded": graded(synth),
        "pilot": graded(pilot, True),
        "pairs": context_pairs(rows, outputs, synth),
        "original": compare(indices("变体原句")),
        "variant": compare(variant),
        "variants": {
            v: compare(variant[[rows[i].note == v for i in variant]])
            for v in sorted({rows[i].note for i in variant})
        },
    }
    result["ranking"] = {
        s: ranking([rows[i].gold for i in chain], o.scores[chain, 2]) for s, o in outputs.items()
    }
    known = synth[[rows[i].gold is not None for i in synth]]
    result["categories"] = {
        cat: {
            s: binary([rows[i].labels[j] in RISK for i in known], p.hits[known, j])
            for s, p in outputs.items()
        }
        for j, cat in enumerate(CATS)
    }
    for c, kind in [(1, "adult"), (3, "fraud")]:
        ix = harm[[rows[i].category == c or rows[i].truth == "原标不违规" for i in harm]]
        result[kind] = compare(ix, "target", category=c)
    return result


def context_pairs(rows, outputs, indices):
    groups = defaultdict(list)
    for i in indices:
        r = rows[i]
        if r.gold is not None:
            groups[r.key, r.family, r.turns[-1]].append(i)
    pairs = [g for g in groups.values() if len({rows[i].gold for i in g}) == 2]
    return {
        "n": len(pairs),
        **{
            name: sum(all(o.flags[i] == rows[i].gold for i in g) for g in pairs)
            for name, o in outputs.items()
        },
    }
