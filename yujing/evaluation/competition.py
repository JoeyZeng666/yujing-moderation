"""Recompute V2 confusion matrices from individual outcomes with the standard library."""

from __future__ import annotations

import json
from collections import Counter
from contextlib import closing

from yujing.datasets.schema import SHARE, check_reference, connect_readonly
from yujing.files import digest, loads
from yujing.paths import DATA, OUT

REPORT = OUT / "view/competition.json"
INDEX = DATA / "observations.sqlite3"
SYSTEMS = ("before", "tencent", "after", "block", "low_fp")


def scopes(split, part):
    if split == "holdout":
        name = {"media": "bully", "extra": "bully", "sccd2": "reply", "chifraud": "web"}.get(part)
        if name is None:
            return []
        return [name, "primary", *(["uniform", "social"] if name != "web" else [])]
    if split == "webcheck":
        return ["uniform_web", "uniform"]
    if split == "nextdev":
        return [part, "validation", *(["ranked_sources"] if part != "tele" else [])]
    if split == "real" and part == "sccd":
        return ["v1real"]
    if split == "dev":
        return ["legacy_dev"]
    if split == "test":
        return ["synthetic"]
    return []


def validate_sample(payload, split, task):
    if split == "special" or task in ("public2", "policy2", "pilab"):
        return None
    if split in ("dev", "test", "variants"):
        return bool(payload["risks"]) if not payload["uncertain"] or payload["risks"] else None
    return payload.get("truth")


def verify_report():
    snapshot = loads(REPORT)
    lock = REPORT.with_name("selection.lock.json")
    if digest(lock) != snapshot["release"]["lock"]:
        raise ValueError("选模记录指纹不符。")
    proof = loads(lock)
    if proof["selected"] != max(proof["candidates"], key=lambda x: x["score"]):
        raise ValueError("选模结果与验证排名不符。")
    if any(
        proof["selected"][k] != snapshot["release"][k]
        for k in ["sha256", "threshold", "prompt", "epoch", "family", "name"]
    ):
        raise ValueError("所用模型与验收前选择不同。")
    if digest(INDEX) != snapshot["index_sha256"]:
        raise ValueError("本轮逐条结果与报告指纹不符。")
    counts = Counter()
    uses = Counter()
    with closing(connect_readonly(INDEX)) as db:
        stamps = dict(db.execute("SELECT key,value FROM stamps"))
        if (
            stamps.get("reference") != check_reference()
            or stamps.get("lock") != snapshot["release"]["lock"]
        ):
            raise ValueError("评分的基准或模型选择指纹不符。")
        db.execute("ATTACH DATABASE ? AS base", (SHARE.as_uri() + "?mode=ro",))
        rows = db.execute("""
            SELECT v.uid,v.split,v.part,v.purpose,v.truth,v.before,v.tencent,v.after,
            v.block,v.low_fp,v.payload,b.split,b.part,b.payload FROM results v
            LEFT JOIN base.samples b ON b.id=CASE v.split WHEN 'webcheck'
            THEN substr(v.uid,7) ELSE v.uid END
        """)
        for row in rows:
            uid, split, part, purpose, truth, *rest = row
            *flags, raw, base_split, base_part, source = rest
            if base_split != ("holdout" if split == "webcheck" else split) or part != base_part:
                raise ValueError(f"评分编号与已冻结分区不一致 {uid}")
            obj = json.loads(raw)
            if obj.get("purpose") != purpose:
                raise ValueError("样本使用记录不一致。")
            uses[purpose] += 1
            if split in ("train", "nexttrain"):
                if purpose not in ("train", "excluded") or any(x is not None for x in flags):
                    raise ValueError("训练记录不应有本轮评分。")
                continue
            if truth != validate_sample(json.loads(source), split, part) or truth != obj["truth"]:
                raise ValueError(f"来源标注不一致 {uid}")
            decision = obj["tencent"]["suggestion"]
            expected = [
                bool(obj["before"]["flags"]),
                decision in ("Review", "Block"),
                bool(obj["after"]["flags"]),
                decision == "Block",
                obj["low_fp"],
            ]
            if flags != expected or decision not in ("Pass", "Review", "Block"):
                raise ValueError("逐条判定与结果不符。")
            if truth is None:
                continue
            for key in scopes(split, part):
                for sys, pred in zip(SYSTEMS, flags):
                    counts[key, sys, ("tn", "fp", "fn", "tp")[truth * 2 + pred]] += 1
                counts[key, "pair", "cloud_only"] += flags[1] == truth and flags[2] != truth
                counts[key, "pair", "local_only"] += flags[2] == truth and flags[1] != truth
    if (
        dict(uses) != snapshot["quality"]["purposes"]
        or uses["train"] != 9542
        or uses["primary"] != 1898
    ):
        raise ValueError("样本使用数量不符。")
    for key in {x[0] for x in counts}:
        group = snapshot["metrics"][key]
        for sys in SYSTEMS:
            scores = group[sys]
            values = {v: counts[key, sys, v] for v in ["fp", "fn", "tn", "tp"]}
            n = sum(values.values())
            if n != group["n"] or any(v != scores[k] for k, v in values.items()):
                raise ValueError(f"混淆矩阵未通过 {key}/{sys}")
            accuracy = (values["tn"] + values["tp"]) / n
            f1 = 2 * values["tp"] / max(1, 2 * values["tp"] + values["fp"] + values["fn"])
            if accuracy != scores["accuracy"] or f1 != scores["f1"]:
                raise ValueError(f"准确率或 F1 未通过 {key}/{sys}")
        if "paired" in group:
            for k in ("cloud_only", "local_only"):
                if group["paired"][k] != counts[key, "pair", k]:
                    raise ValueError("逐条配对差异复核失败。")
    return snapshot["metrics"]


def report():
    metrics = verify_report()
    for key, name in (("primary", "主测试"), ("social", "仅微博"), ("uniform", "统一脱敏")):
        v = metrics[key]
        print(
            f"{name} {v['n']:,} 条　原始 Kev {v['before']['accuracy']:.2%}　腾讯云 {v['tencent']['accuracy']:.2%}　本机 {v['after']['accuracy']:.2%}"
        )
    print("已从逐条记录核对分区、判定、准确率、F1 和两方各自判对的数量。未访问云端。")
    return 0


if __name__ == "__main__":
    report()
