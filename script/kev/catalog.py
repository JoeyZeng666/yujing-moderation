"""Materialize page-sized reads from Excel and archived predictions for the local app."""

import csv
import sqlite3
from collections import Counter
from contextlib import closing

from .common import CATALOG, CATS, GRADES, RESULTS, STAGES, compact

SCHEMA = """
CREATE TABLE samples (
    seq INTEGER PRIMARY KEY,
    sheet TEXT NOT NULL, uid TEXT NOT NULL UNIQUE, family TEXT, source TEXT, scope TEXT,
    truth TEXT, ref TEXT, chat TEXT, note TEXT, split_key TEXT, categories TEXT,
    dev_before TEXT, dev_after TEXT, fixed_before TEXT, fixed_after TEXT,
    details TEXT NOT NULL
);
CREATE INDEX sample_page ON samples(sheet,seq);
CREATE INDEX source_page ON samples(sheet,source,seq);
CREATE INDEX scope_page ON samples(sheet,scope,seq);
CREATE INDEX truth_page ON samples(sheet,truth,seq);
CREATE INDEX group_page ON samples(family);
CREATE TABLE meta (name TEXT PRIMARY KEY, value TEXT);
"""


def grade_bucket(level):
    return level if level in {"P0", "P1"} else "其他"


def compare_row(row, pred, i):
    if row.gold is None:
        return "未计分"
    if row.grade and row.key != "variants":
        ref = grade_bucket(row.grade)
        actual = grade_bucket(pred.grade[i])
        if ref == actual:
            return "正确"
        if "其他" not in (ref, actual):
            return "错级"
        return "误报" if ref == "其他" else "漏报"
    if row.key == "harm" and row.category is None:
        actual = bool(pred.hits[i, 1] or pred.hits[i, 3])
    elif row.key in {"chain", "harm", "other2", "bank2", "money2", "fbs"}:
        actual = bool(pred.hits[i, row.category])
    else:
        actual = bool(pred.flags[i])
    if actual == row.gold:
        return "正确"
    return "漏报" if row.gold else "误报"


def scoring_rule(row):
    if row.gold is None:
        return "无充分标签"
    if row.grade and row.key != "variants":
        return "P0 / P1 / 其他"
    if row.key == "harm" and row.category is None:
        return "色情或诈骗"
    if row.key in {"chain", "harm", "other2", "bank2", "money2", "fbs"}:
        return CATS[row.category] + "单项"
    return "任一风险"


def model_row(result, i):
    return {
        "grade": str(result.grade[i]),
        "flags": {
            cat: GRADES[int(level)]
            for cat, level in zip(CATS, result.levels[i], strict=True)
            if level
        },
    }


def record(sheet, row, i, outputs, receipt):
    details = {
        "labels": dict(zip(CATS, row.labels, strict=True)),
        "uncertain": row.uncertain,
        "rule": scoring_rule(row) if outputs else "未做训练集评测",
        "cloud": receipt.get("suggestion"),
        "pilot": receipt.get("pilot"),
    }
    for policy, preds in outputs.items():
        details[policy] = {
            s: {**model_row(preds[s], i), "result": compare_row(row, preds[s], i)} for s in STAGES
        }
    verdicts = [
        details[m][s]["result"] if outputs else None for m in ("dev", "fixed") for s in STAGES
    ]
    cats = " ".join(c for c, v in zip(CATS, row.labels, strict=True) if v and v != "无关")
    ref = (
        f"{CATS[row.category]} · {'风险' if row.gold else '正常'}"
        if row.category is not None
        else row.truth
    )
    entry = (
        sheet,
        row.uid,
        row.family,
        row.source,
        row.use,
        row.truth,
        ref,
        row.chat,
        row.note,
        row.key,
        cats,
        *verdicts,
        compact(details),
    )
    return entry, details


def insert_sheet(db, sheet, rows, outputs, cloud, writer):
    def stream():
        for i, row in enumerate(rows):
            entry, details = record(sheet, row, i, outputs, cloud.get(row.uid, {}))
            if outputs:
                values = [sheet, row.uid, row.source, row.use, entry[6], details["rule"]]
                for mode in ("dev", "fixed"):
                    for stage in STAGES:
                        item = details[mode][stage]
                        marks = " ".join(k + v for k, v in item["flags"].items())
                        values.extend((item["grade"], marks, item["result"]))
                writer.writerow([*values, details["cloud"], details["pilot"]])
            yield entry

    db.executemany("INSERT INTO samples VALUES (NULL,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", stream())


def index(sheets, predictions, cloud):
    """Only the workbook contains reference text. This derived index can be rebuilt."""
    temp = CATALOG.with_suffix(".building")
    if temp.exists():
        raise FileExistsError(f"存在另一次构建的中间文件 {temp.name}。")
    path = RESULTS / "逐条判断.csv"
    csv_temp = path.with_suffix(".tmp")
    info = {}
    with (
        closing(sqlite3.connect(temp)) as db,
        csv_temp.open("w", encoding="utf-8-sig", newline="") as f,
    ):
        db.executescript(SCHEMA)
        writer = csv.writer(f)
        writer.writerow(
            [
                "分区",
                "编号",
                "来源",
                "用途",
                "参考",
                "核对范围",
                *[
                    f"{mode}{stage}{label}"
                    for mode in ("验证阈值", "固定阈值")
                    for stage in ("训练前", "训练后")
                    for label in ("等级", "类别", "核对")
                ],
                "腾讯云历史建议",
                "历史试标",
            ]
        )
        with db:
            for sheet, rows in sheets.items():
                insert_sheet(db, sheet, rows, predictions.get(sheet, {}), cloud, writer)
                info[sheet] = {
                    "count": len(rows),
                    "sources": Counter(r.source for r in rows),
                    "scopes": Counter(r.use for r in rows),
                    "labels": Counter(r.truth for r in rows),
                }
            db.execute("INSERT INTO meta VALUES ('sheets',?)", (compact(info),))
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("分页索引完整性检查失败。")
    temp.replace(CATALOG)
    csv_temp.replace(path)
    return info
