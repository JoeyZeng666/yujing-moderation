"""Optional recovery for a fresh checkout without the private workbook.

Only read the pinned upstream sources. Never materialize parallel JSONL partitions.
"""

import csv
import json
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

from yujing.curation.candidates import candidate_sources
from yujing.curation.holdout import test_sources
from yujing.curation.language import mask
from yujing.curation.public import PUBLIC, feeds, samples, sanitize
from yujing.curation.sources import BASE, verify
from yujing.datasets.schema import LOCAL, SHARE, fingerprint, workbook_path
from yujing.datasets.workbook import index_copy, restore_body


def public_records(db):
    """Resolve immutable source positions without copying any historical scores."""
    for source in (test_sources(), candidate_sources()):
        for record in source:
            yield record.uid, record.turns
    wanted = {
        int(r[0].split("-")[-1]) for r in db.execute("SELECT id FROM samples WHERE part='telegram'")
    }
    with ZipFile(BASE / "telegram.zip") as z, z.open("labeled_messages_v1.csv") as stream:
        reader = csv.reader(TextIOWrapper(stream, encoding="utf-8-sig", newline=""))
        next(reader)
        for i, row in enumerate(reader, 1):
            if i in wanted:
                _, category, _, intent, _, _, _, text, _ = row
                ad = category in {"广告", "色情", "违法"} or intent in {"交易", "诱导"}
                yield f"telegram-{i:07d}", ["A：" + mask(mask(text, advertisement=ad))]
    previous = {
        (file, line): uid for uid, file, line in db.execute("SELECT id,file,line FROM origins")
    }
    for rows in feeds().values():
        for entry in rows:
            if uid := previous.get((entry["file"], entry["row"])):
                yield uid, entry["turns"]

    def safe(text):
        return ["A：" + sanitize(text).replace("：", "﹕")] if text else ["A：…"]

    for dataset, _, n, text in samples():
        part = "diagcold" if dataset == "COLD" else "diagharm"
        yield f"{part}-{n + 1:04d}", safe(text)
    with (PUBLIC / "cold/train.csv").open(encoding="utf-8-sig", newline="") as f:
        for n, row in enumerate(csv.DictReader(f), 1):
            yield f"cold-{n:04d}", safe(row["TEXT"].strip())


def restore(*, download: bool = True, target: Path = LOCAL):
    if target.resolve() == LOCAL.resolve() and workbook_path().exists():
        raise ValueError("本机已有 Excel。请使用 python -m yujing data 更新，避免覆盖复核意见。")
    verify(download=download)
    with index_copy(SHARE, target) as (db, meta):
        required = dict(
            db.execute(
                """SELECT s.id,f.body FROM samples s JOIN frozen f USING(id)
               WHERE json_extract(payload,'$.public')=1"""
            )
        )
        count = len(required)
        for uid, turns in public_records(db):
            if uid not in required:
                continue
            if fingerprint("\n".join(turns)) != required.pop(uid):
                raise ValueError(f"原始文本校验失败 {uid}")
            payload = db.execute("SELECT payload FROM samples WHERE id=?", (uid,)).fetchone()[0]
            restore_body(db, json.loads(payload), turns)
        if required:
            raise ValueError(f"缺少 {len(required)} 条原始记录，保留原索引。")
        meta["source"] = "local"
    print(f"已按冻结指纹恢复 {count:,} 条本地脱敏记录。")
