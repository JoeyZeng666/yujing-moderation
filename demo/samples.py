"""Allowlisted filters and bounded, read-only SQLite pagination."""

import json
import sqlite3
from contextlib import closing

from kev.common import CATALOG, CATS


def page(filters):
    number = integer(filters.get("page", "1"), 1, 1_000_000)
    size = integer(filters.get("size", "10"), 1, 20)
    sheet = filters.get("sheet", "测试集")
    policy = filters.get("policy", "dev")
    if sheet not in ("训练集", "验证集", "测试集") or policy not in ("dev", "fixed"):
        raise ValueError("分区或阈值方案无效。")
    where = ["sheet=?"]
    args = [sheet]
    for field in ("scope", "source", "truth", "family"):
        if value := filters.get(field):
            where.append(f"{field}=?")
            args.append(value)
    if cat := filters.get("category"):
        if cat not in CATS:
            raise ValueError("类别无效。")
        where.append("instr(categories,?)>0")
        args.append(cat)
    for key in ("query", "note"):
        if value := filters.get(key, "").strip():
            if len(value) > 120:
                raise ValueError("请缩短关键词。")
            if key == "query":
                where.append("(instr(lower(chat),lower(?))>0 OR instr(lower(uid),lower(?))>0)")
                args.extend((value, value))
            else:
                where.append("instr(note,?)>0")
                args.append(value)
    if result := filters.get("result"):
        before, after = f"{policy}_before", f"{policy}_after"
        if result == "改对":
            where.append(f"{after}='正确' AND {before}!='正确'")
        elif result == "改错":
            where.append(f"{before}='正确' AND {after}!='正确'")
        elif result in ("正确", "误报", "漏报", "错级", "未计分"):
            where.append(f"{after}=?")
            args.append(result)
        else:
            raise ValueError("核对条件无效。")
    clause = " WHERE " + " AND ".join(where)
    with closing(sqlite3.connect(CATALOG.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        count = db.execute("SELECT COUNT(*) FROM samples" + clause, args).fetchone()[0]
        pages = max(1, (count + size - 1) // size)
        number = min(number, pages)
        records = db.execute(
            "SELECT uid,family,source,scope,ref,truth,chat,note,details FROM samples"
            + clause
            + " ORDER BY (chat = ''), seq LIMIT ? OFFSET ?",
            [*args, size, size * (number - 1)],
        )
        rows = []
        for item in records:
            row = dict(item)
            details = json.loads(row.pop("details"))
            row["models"] = details.get(policy)
            for k in ("labels", "uncertain", "cloud", "pilot", "rule"):
                row[k] = details[k]
            rows.append(row)
    return {"total": count, "page": number, "size": size, "pages": pages, "rows": rows}


def integer(raw, low, high):
    if (
        not isinstance(raw, str)
        or not raw.isascii()
        or not raw.isdecimal()
        or len(raw) > 7
        or not low <= int(raw) <= high
    ):
        raise ValueError(f"分页参数应介于 {low} 和 {high} 之间。")
    return int(raw)
