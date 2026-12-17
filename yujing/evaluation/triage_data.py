"""Join frozen decisions to separate action references. No models, keys, or raw text."""

from __future__ import annotations

import csv
import json
from contextlib import closing
from dataclasses import replace
from functools import lru_cache

from yujing.datasets.schema import SHARE, check_reference, connect_readonly
from yujing.evaluation.competition import INDEX, REPORT
from yujing.evaluation.pilot import select_ids
from yujing.evaluation.triage import CLOUD, GRADES, Case
from yujing.files import digest, loads
from yujing.paths import DATA, ROOT

PILOT = DATA / "triage-pilot.csv"
PROTOCOL = ROOT / "docs/triage-policy.md"
PILOT_HASH = "e693ed7d07fd1fde4083ace4ea7c34293c1b2fdce1a7ce03281f9c1913f377d6"
PROTOCOL_HASH = "2c0551dc9ad23b6d5c5149ae9cba97089392da9f32e4803d516a86e8da682c74"
SOURCES = {"pilot": "holdout", "mine": "holdout", "dialogs": "test", "variants": "variants"}
VOTES = {"0": "P0", "1": "P1", "2": "P2", "n": "NONE", "u": "UNKNOWN"}


def labels(db):
    if digest(PILOT) != PILOT_HASH or digest(PROTOCOL) != PROTOCOL_HASH:
        raise ValueError("试标或事前记录的处置规则有变化。")
    ids = select_ids(db)
    with PILOT.open(encoding="utf-8-sig", newline="") as f:
        records = csv.reader(f)
        if next(records) != ["序号", "样本编号", "AI试标", "理由类别"]:
            raise ValueError("试标列名不符。")
        result = {}
        for i, (uid, fields) in enumerate(zip(ids, records, strict=True), 1):
            number, key, grade, reason = fields
            if number != str(i) or key != uid or grade not in GRADES or not reason:
                raise ValueError("试标的抽样顺序或分级无效。")
            result[key] = (i, grade, reason)
    return result


def decisions(raw):
    payload = json.loads(raw)
    cloud = payload["tencent"]["suggestion"]
    local = payload["after"]
    grade = local["level"]
    flags = local["flags"]
    if cloud not in CLOUD or grade not in GRADES:
        raise ValueError("未识别的云端建议或模型等级。")
    if grade != min(flags.values(), default=grade) or bool(flags) != (grade in ("P0", "P1", "P2")):
        raise ValueError("本机等级与分类判断不一致。")
    return {"tencent": cloud, "after": grade}


@lru_cache(maxsize=1)
def records():
    """Cache compact decisions only. Text is loaded for a single review page on demand."""
    snapshot = loads(REPORT)
    if digest(INDEX) != snapshot["index_sha256"]:
        raise ValueError("逐条结果与主评测不符。")
    cases = {"pilot": [], "dialogs": [], "variants": []}
    observed = []
    with closing(connect_readonly(SHARE)) as db:
        pilot = labels(db)
        db.execute("ATTACH DATABASE ? AS b", (INDEX.as_uri() + "?mode=ro",))
        stamps = dict(db.execute("SELECT key, value FROM b.stamps"))
        if (
            stamps["reference"] != check_reference()
            or stamps["lock"] != snapshot["release"]["lock"]
        ):
            raise ValueError("分区或已选模型与主评测不符。")
        rows = db.execute("""
            SELECT s.id, s.split, s.part, s.grade, json_extract(s.payload,'$.risks'),
                   v.payload, v.purpose, json_extract(s.payload,'$.label')
            FROM samples s JOIN b.results v ON v.uid=s.id AND s.split=v.split
            WHERE s.split IN ('test','variants','holdout') ORDER BY s.seq
        """)
        for uid, split, part, grade, raw, value, purpose, label in rows:
            values = decisions(value)
            if split == "holdout":
                observed.append((part, purpose, label, values))
                if uid in pilot:
                    i, level, reason = pilot[uid]
                    cases["pilot"].append(Case(uid, level, values, reason, i))
                continue
            risks = json.loads(raw)
            if grade not in GRADES or grade != min(risks.values(), default=grade):
                raise ValueError("缺少原始分级。")
            key = "dialogs" if split == "test" else "variants"
            cases[key].append(Case(uid, grade, values))
    cases["pilot"].sort(key=lambda row: row.position)
    if {k: len(v) for k, v in cases.items()} != {"pilot": 300, "dialogs": 512, "variants": 400}:
        raise ValueError("处置评估的样本清单不完整。")
    if len(observed) != 2511:
        raise ValueError("缺少公开测试记录。")
    return cases, observed


def for_scope(scope, votes=""):
    if scope not in SOURCES:
        raise ValueError("请选择可用的样本来源。")
    fixed, _ = records()
    if scope != "mine":
        if votes:
            raise ValueError("只在我的盲评中接受个人标注。")
        return fixed[scope]
    cohort = fixed["pilot"]
    if len(votes) != len(cohort) or any(c != "-" and c not in VOTES for c in votes):
        raise ValueError("个人标注无效。")
    return [
        replace(row, grade=VOTES[code], reason="")
        for row, code in zip(cohort, votes, strict=True)
        if code != "-"
    ]
