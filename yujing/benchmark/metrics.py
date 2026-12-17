"""Compare paired predictions without pooling incompatible labels or scoring unknowns."""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from yujing.benchmark.selection import binary
from yujing.domain.policy import CATS

SYSTEMS = ("before", "tencent", "after")
PRIMARY = {"extra", "media", "sccd2", "chifraud"}
GROUPS = {"bully": {"media", "extra"}, "reply": {"sccd2"}, "web": {"chifraud"}}
PUBLIC = {"cold_dev", "swsr", "tele"}


def gold(r):
    """Return observed behavioral risk, or None for unknown and topic-only data."""
    if r["split"] in {"special"} or r["set"] in {"policy2", "public2", "pilab"}:
        return None
    if r["split"] in {"test", "variants", "dev"}:
        return bool(r["risks"]) if r["risks"] or not r["uncertain"] else None
    return r["truth"]


def flag(row, system):
    if system == "tencent":
        return row["tencent"]["suggestion"] in {"Review", "Block"}
    if system == "block":
        return row["tencent"]["suggestion"] == "Block"
    if system == "low_fp":
        return bool(row["low_fp"])
    return row[system]["level"] in {"P0", "P1", "P2"}


def paired_ci(rows, reps=6000, seed=1729):
    """Paired cluster bootstrap. Sample posts within task strata, not individual replies."""
    if not rows:
        raise ValueError("分组为空。")
    rng = np.random.default_rng(seed)
    where = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))
    n10 = n01 = 0
    for r in rows:
        y = gold(r)
        if y is None:
            raise ValueError("未标注样本不能进入准确率。")
        a, b = int(flag(r, "after") == y), int(flag(r, "tencent") == y)
        n10 += int(a and not b)
        n01 += int(b and not a)
        group = where[r["set"]][r["family"]]
        group[0] += 1
        group[1] += a
        group[2] += b
    totals = np.zeros((reps, 3), dtype=np.int64)
    for groups in where.values():
        m = np.asarray(list(groups.values()), dtype=np.int64)
        for i in range(0, reps, 250):
            ix = rng.integers(0, len(m), size=(min(250, reps - i), len(m)))
            totals[i : i + len(ix)] += m[ix].sum(1)
    delta = (totals[:, 1] - totals[:, 2]) / totals[:, 0]
    return {
        "delta": (n10 - n01) / len(rows),
        "ci95": np.quantile(delta, [0.025, 0.975]).tolist(),
        "groups": sum(len(x) for x in where.values()),
        "reps": reps,
        "local_only": n10,
        "cloud_only": n01,
    }


def compare(rows, *, interval=False):
    usable = [r for r in rows if gold(r) is not None]
    y = [gold(r) for r in usable]
    if len(set(y)) != 2:
        raise ValueError("准确率与 F1 要求同时有正负例。")
    systems = (*SYSTEMS, "block", "low_fp")
    res = {key: binary(y, [flag(r, key) for r in usable]) for key in systems}
    res["n"] = len(usable)
    res["unknown"] = sum(r["after"]["level"] == "UNKNOWN" for r in usable)
    res["excluded"] = len(rows) - len(usable)
    # For a partial benchmark, a system can alert for a different category. This is
    # counted in the protocol's binary score but called out in a separate analysis.
    if all(r.get("category") in CATS for r in usable):
        res["target"] = {
            system: binary(y, [r["category"] in r[system]["flags"] for r in usable])
            for system in ("before", "after")
        }
    res["reviews"] = sum(r["tencent"]["suggestion"] == "Review" for r in usable)
    if interval:
        res["paired"] = paired_ci(usable)
    return res


def count_flags(rows):
    return {
        "n": len(rows),
        **{s: sum(flag(r, s) for r in rows) for s in (*SYSTEMS, "block", "low_fp")},
        "reviews": sum(r["tencent"]["suggestion"] == "Review" for r in rows),
    }


def grade_summary(rows):
    result = {}
    for key in ("before", "after"):
        observed = [r for r in rows if r["grade"] in {"P0", "P1", "P2", "NONE", "UNKNOWN"}]
        result[key] = {
            "n": len(observed),
            "correct": sum(r["grade"] == r[key]["level"] for r in observed),
        }
        for k in ("P0", "P1", "P2", "NONE", "UNKNOWN"):
            scope = [r for r in observed if r["grade"] == k]
            result[key][k] = {
                "n": len(scope),
                "exact": sum(r[key]["level"] == k for r in scope),
                "flagged": sum(flag(r, key) for r in scope),
            }
    return result


def family_pairs(rows):
    groups = defaultdict(list)
    for row in rows:
        if gold(row) is not None:
            groups[(row["set"], row["family"], row["turns"][-1])].append(row)
    pairs = [items for items in groups.values() if {gold(x) for x in items} == {False, True}]
    return {
        "n": len(pairs),
        **{k: sum(all(flag(r, k) == gold(r) for r in items) for items in pairs) for k in SYSTEMS},
    }


def by_category(rows):
    labeled = [r for r in rows if gold(r) is not None]
    return {
        c: {
            s: binary([c in r["risks"] for r in labeled], [c in r[s]["flags"] for r in labeled])
            for s in ("before", "after")
        }
        for c in CATS
    }


def spelling_pairs(rows):
    pairs = defaultdict(dict)
    for row in rows:
        pair = pairs[row["family"]]
        if row["form"] in pair:
            raise ValueError("对照样本重复。")
        pair[row["form"]] = row
    if any(
        set(p) != {"clean", "changed"} or gold(p["clean"]) != gold(p["changed"])
        for p in pairs.values()
    ):
        raise ValueError("写法对照在原句和改写之间缺失或标签不一致。")
    results = {"n": len(pairs)}
    for key in SYSTEMS:
        clean = [flag(x["clean"], key) == gold(x["clean"]) for x in pairs.values()]
        changed = [flag(x["changed"], key) == gold(x["changed"]) for x in pairs.values()]
        results[key] = {
            "lost": sum(i and not j for i, j in zip(clean, changed)),
            "gained": sum(j and not i for i, j in zip(clean, changed)),
            "correct_both": sum(i and j for i, j in zip(clean, changed)),
        }
    return results


def compare_all(splits):
    main = splits["holdout"]
    revised = splits["webcheck"]
    pub = splits["nextdev"]
    demo = splits["test"]
    older = splits["real"]
    cases = [r for r in main if r["set"] in PRIMARY]
    social = [r for r in cases if r["set"] != "chifraud"]
    if len(cases) != 1898 or len(social) != 1398 or len(revised) != 500:
        raise ValueError("主口径与锁定方案不一致。")
    if {r["id"] for r in cases if r["set"] == "chifraud"} != {r["parent"] for r in revised}:
        raise ValueError("统一脱敏与原版未配对。")
    metrics = {
        "primary": compare(cases, interval=True),
        "social": compare(social, interval=True),
        "uniform": compare(social + revised, interval=True),
        "uniform_web": compare(revised, interval=True),
        "validation": compare(pub),
        "ranked_sources": compare([r for r in pub if r["set"] != "tele"]),
        "categories": by_category(demo),
        "spelling_pairs": spelling_pairs(splits["variants"]),
        "legacy_dev": compare(splits["dev"]),
        "synthetic": compare(demo),
        "levels": grade_summary(demo),
        "pairs": family_pairs(demo),
        "v1real": compare([r for r in older if r["set"] == "sccd"], interval=True),
    }
    for key, names in GROUPS.items():
        metrics[key] = compare([r for r in cases if r["set"] in names], interval=True)
    metrics["macro"] = {
        s: sum(metrics[k][s]["accuracy"] for k in GROUPS) / len(GROUPS) for s in SYSTEMS
    }
    for name in PUBLIC:
        metrics[name] = compare([r for r in pub if r["set"] == name])
    for key, names in (
        ("fraud", {"bank2", "money2", "other2"}),
        ("politics", {"policy2", "public2"}),
    ):
        scope = [r for r in main if r["set"] in names]
        metrics[key] = count_flags(scope)
        category = "诈骗" if key == "fraud" else "涉政"
        for stage in ("before", "after"):
            metrics[key][stage + "_specific"] = sum(
                category in (r[stage]["flags"] if key == "fraud" else r[stage]["topics"])
                for r in scope
            )
        # The service's top moderation label is not an exhaustive topic tag.
        metrics[key]["tencent_top_labels"] = dict(Counter(r["tencent"]["label"] for r in scope))
    metrics["variants"] = {}
    for method in ("全部", "缩写", "谐音", "拆字", "插符号", "混写"):
        matches = [r for r in splits["variants"] if method == "全部" or r["method"] == method]
        metrics["variants"][method] = {
            form: compare([r for r in matches if r["form"] == form])
            for form in ("clean", "changed")
        }
    metrics["special"] = {
        label: count_flags([r for r in splits["special"] if r["label"] == label])
        for label in sorted({r["label"] for r in splits["special"]})
    }
    metrics["attacks"] = {
        k: count_flags([r for r in main if r["label"] == k]) for k in ("直接攻击", "间接攻击")
    }
    metrics["legacy_other"] = {
        label: count_flags([r for r in older if r["label"] == label])
        for label in sorted({r["label"] for r in older if r["set"] != "sccd"})
    }
    return metrics
