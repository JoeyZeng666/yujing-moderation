"""Recompute the published comparison using locked, per-example scores only."""

from __future__ import annotations

import json
from contextlib import closing

from yujing.datasets.schema import (
    PARTITIONS,
    SHARE,
    check_reference,
    connect_readonly,
)
from yujing.domain.policy import CATS
from yujing.evaluation.independent import score_public, score_variant
from yujing.evaluation.metrics import ranking, summary
from yujing.files import loads
from yujing.paths import OUT
from yujing.tools.weights import verify_selected


def check(actual, expected, field):
    if actual != expected:
        raise ValueError(f"记录与报告不一致　{field}")


def verify_splits(db):
    meta = json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])
    check(meta["source"], "share", "基准类型")
    check(
        dict(db.execute("SELECT split,count(*) FROM samples GROUP BY split")), meta["stats"], "分区"
    )
    check(
        db.execute("SELECT count(*) FROM frozen").fetchone()[0],
        sum(meta["stats"].values()),
        "冻结样本",
    )
    check(
        db.execute("""SELECT count(*) FROM samples
          WHERE json_extract(payload,'$.public') AND json_extract(payload,'$.turns') IS NOT NULL""").fetchone()[
            0
        ],
        0,
        "公开索引包含第三方原文",
    )
    seen, groups, parts = set(), {}, {}
    query = """SELECT s.split, s.family, s.part, f.body,
                      json_extract(s.payload, '$.extra.post_row')
               FROM samples s JOIN frozen f USING (id)"""
    prior_posts = {
        r[0] for r in db.execute("SELECT DISTINCT post FROM origins WHERE post IS NOT NULL")
    }
    for split, family, source, sha, post in db.execute(query):
        if split not in PARTITIONS:
            continue
        if sha in seen or groups.setdefault(family, split) != split:
            raise ValueError("新版分区正文或组号重复。")
        seen.add(sha)
        side = "test" if split in {"holdout", "special", "unlabeled"} else "development"
        if parts.setdefault(source, side) != side or (source == "sccd2" and post in prior_posts):
            raise ValueError("检测到跨集的来源或微博原帖。")
    return meta["stats"]


def decision(packet: dict) -> dict:
    """Expand archived label and score arrays into the evaluation contract."""
    return {
        "overall_level": packet["level"],
        "categories": {
            key: {
                "level": packet["flags"].get(key),
                "related": key in packet["topics"],
                "risk_score": packet["scores"][i],
            }
            for i, key in enumerate(CATS)
        },
    }


def archived(db, part):
    records = [
        json.loads(r[0])
        for r in db.execute(
            "SELECT payload FROM samples WHERE part=? OR split=? ORDER BY seq", (part, part)
        )
    ]
    predictions = {stage: [decision(r[stage]) for r in records] for stage in ("before", "enhanced")}
    return records, predictions


def operating_points(records, packet):
    """Offline diagnostic at equal recall. Never install a threshold from this benchmark."""
    positions = [i for i, r in enumerate(records) if r["set"] == "sccd"]
    y = [
        {"risks": {"骚扰": "P1"} if records[i]["truth"] else {}, "uncertain": False}
        for i in positions
    ]
    result = {}
    for stage, scores in packet.items():
        focused = [{"categories": {"骚扰": scores[i]["categories"]["骚扰"]}} for i in positions]
        curve = ranking(y, focused)
        result[stage] = {k: curve["targets"]["90"][k] for k in ("tp", "fp")}
    return result


def verify():
    check_reference()
    verify_selected()
    with closing(connect_readonly(SHARE)) as db:
        verify_splits(db)
        questions, answers = archived(db, "challenge")
        variants, changed = archived(db, "variants")
        records, results = archived(db, "real")
    current = loads(OUT / "view/metrics.json")["runs"]["challenge"]
    for key, slot in (("before", "before"), ("enhanced", "after")):
        item = summary(questions, answers[key])
        check({k: item[k] for k in current[slot]}, current[slot], "合成盲测 " + slot)
    for row in records:
        row.update(
            source=row["set"].upper(),
            cluster=row["family"],
            bucket=row["label"],
            expected_risk=row["truth"],
        )
    public = score_public(records, results)
    view = loads(OUT / "view/independent.json")
    check(public, view["public"], "公开验收")
    check(score_variant(variants, changed), view["variants"], "写法对照")
    return {
        "微博骚扰": [public["sccd"][k] for k in ("before", "enhanced")],
        "合成风险": [current[k]["risk"] for k in ("before", "after")],
        "等召回诊断": operating_points(records, results),
    }


def report():
    metrics = verify()
    for name in ("微博骚扰", "合成风险"):
        old, new = metrics[name]
        print(
            f"{name}　F1 {old['f1']:.1%} → {new['f1']:.1%}　"
            f"误报 {old['fp']} → {new['fp']}　漏报 {old['fn']} → {new['fn']}"
        )
    p = metrics["等召回诊断"]
    print(f"微博召回率 90% 时，误报 {p['before']['fp']} → {p['enhanced']['fp']}。仅作历史诊断。")
    print("已复核旧版公开验收、合成盲测和写法对照。")
    from yujing.datasets.manifests import verify as verify_manifests
    from yujing.evaluation.competition import report as audit_current
    from yujing.evaluation.performance import verify as verify_performance
    from yujing.evaluation.triage_report import audit as audit_grades

    result = audit_current()
    audit_grades()
    verify_manifests()
    print("已复核训练、验证和测试三份 CSV。")
    print(f"已复核 {verify_performance():,} 次 HTTP 请求的容量统计。")
    return result
