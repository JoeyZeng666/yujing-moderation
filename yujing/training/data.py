"""The only fitting inputs are fully labeled, approved business train/dev records."""

import json
from contextlib import closing

from yujing.datasets.schema import LOCAL, compact, connect_readonly, fingerprint
from yujing.datasets.workbook import sync


def fitting_rows(db, split: str) -> list[dict]:
    if split not in {"custom_train", "custom_dev"}:
        raise ValueError("只能使用业务训练或业务验证工作表。")
    cursor = db.execute(
        """SELECT payload FROM samples WHERE split=? AND grade<>'UNLABELED'
           AND json_extract(payload,'$.review')='标注合理' ORDER BY id""",
        (split,),
    )
    return [
        {k: record[k] for k in ("id", "family", "turns", "topics", "risks", "uncertain")}
        for record in (json.loads(r[0]) for r in cursor)
    ]


def prepare():
    status = sync()
    with closing(connect_readonly(LOCAL)) as db:
        if (
            json.loads(db.execute("SELECT payload FROM meta").fetchone()[0]).get("workbook")
            != status
        ):
            raise ValueError("工作簿与索引不符，请重新同步。")
        rows = fitting_rows(db, "custom_train")
        dev = fitting_rows(db, "custom_dev")
    if not rows or not dev:
        raise ValueError("业务训练和业务验证均需完整标注，并在复核意见中选「标注合理」。")
    if {r["family"] for r in rows} & {r["family"] for r in dev}:
        raise ValueError("训练与验证存在同组样本。")
    hashes = {"train_sha256": fingerprint(compact(rows)), "dev_sha256": fingerprint(compact(dev))}
    return rows, dev, hashes
