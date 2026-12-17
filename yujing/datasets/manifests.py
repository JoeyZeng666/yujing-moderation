"""Rebuild reader-friendly splits from the two published, read-only snapshots."""

from __future__ import annotations

import argparse
import csv
import io
import json
from collections import Counter
from contextlib import closing

from yujing.datasets.schema import SHARE, check_reference, connect_readonly
from yujing.domain.decisions import label
from yujing.domain.policy import CATS
from yujing.paths import DATA

SIZES = {"train": 9542, "validation": 1753, "test": 6820}
GROUPS = {
    "train": "train",
    "rank": "validation",
    "threshold": "validation",
    "diagnostic": "validation",
    "primary": "test",
    "supplement": "test",
}
HEADER = [
    "样本编号",
    "同组编号",
    "用途",
    "分区",
    "数据来源",
    "原始定位",
    "任务",
    "类别",
    "来源标签",
    "原任务是否为正例",
    "参考等级",
    *CATS,
    "信息不足",
    "合成对话",
    "Kev",
    "腾讯云建议",
    "MacBERT",
]
DEST = DATA / "splits"


def cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        raise ValueError("Untrusted spreadsheet formula")
    return text


def columns(record, scores, name):
    synthetic = "turns" in record
    if synthetic and (
        record.get("public") or record["split"] not in {"train", "dev", "test", "variants"}
    ):
        raise ValueError("Unexpected message text in public index")
    tags = []
    if synthetic:
        tags = [record["risks"].get(c, "仅相关" if c in record["topics"] else "无关") for c in CATS]
        name = "项目合成 · " + name
    return [
        record["id"],
        record["family"],
        scores["purpose"],
        record["split"],
        name,
        record["source"],
        "四类分级" if synthetic else record.get("task"),
        record.get("category"),
        record.get("label"),
        record.get("truth"),
        label(record) if synthetic else "",
        *(tags if synthetic else [""] * len(CATS)),
        record.get("uncertain") if synthetic else "",
        " / ".join(record.get("turns", [])),
        scores.get("before", {}).get("level"),
        scores.get("tencent", {}).get("suggestion"),
        scores.get("after", {}).get("level"),
    ]


def render():
    check_reference()
    buffers = {group: io.StringIO(newline="") for group in SIZES}
    writers = {key: csv.writer(buf, lineterminator="\n") for key, buf in buffers.items()}
    for writer in writers.values():
        writer.writerow(HEADER)
    counts = Counter()
    families = {}
    with closing(connect_readonly(SHARE)) as db:
        db.execute("ATTACH ? AS obs", ((DATA / "observations.sqlite3").as_uri() + "?mode=ro",))
        names = json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])["label"]
        rows = db.execute("""
            SELECT s.payload,r.payload FROM samples s JOIN obs.results r ON r.uid=s.id
            WHERE r.purpose != 'excluded'
            ORDER BY CASE r.purpose WHEN 'primary' THEN 0 ELSE 1 END, s.seq
        """)
        for sample, result in rows:
            r, scores = json.loads(sample), json.loads(result)
            group = GROUPS[scores["purpose"]]
            if families.setdefault(r["family"], group) != group:
                raise ValueError("A conversation family spans multiple splits")
            fields = columns(r, scores, names[r["set"]])
            writers[group].writerow(cell(x) for x in fields)
            counts[group] += 1
    if counts != SIZES:
        raise ValueError("Unexpected split sizes")
    return {key: buf.getvalue().encode("utf-8-sig") for key, buf in buffers.items()}


def verify(write=False):
    if write:
        DEST.mkdir(exist_ok=True)
    for key, data in render().items():
        path = DEST / f"{key}.csv"
        if write:
            path.write_bytes(data)
        if path.read_bytes() != data:
            raise ValueError(f"{path.name} 与冻结数据不一致")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    verify(parser.parse_args().write)
    print("已核对训练、验证和测试清单。")
