"""Paginated, read-only SQLite queries. Each request uses its own short-lived connection."""

from __future__ import annotations

import json
import math
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qs

from yujing.datasets.schema import LOCAL, PAGE, SHARE, connect_readonly, searchable
from yujing.domain.policy import CATS
from yujing.web import observations


def connect(database: Path | None = None) -> sqlite3.Connection:
    path = database or (LOCAL if LOCAL.is_file() else SHARE)
    return connect_readonly(path)


def parameters(query_string: str) -> dict[str, str]:
    if len(query_string) > 2300:
        raise ValueError("请求参数过长。")
    raw = parse_qs(query_string, keep_blank_values=False, max_num_fields=14)
    if any(len(values) != 1 or len(values[0]) > 100 for values in raw.values()):
        raise ValueError("每个筛选项只接受一个简短参数。")
    return {key: values[0] for key, values in raw.items()}


def integer(value: str, minimum: int = 0) -> int:
    if len(value) > 7 or not value.isdecimal() or int(value) < minimum:
        raise ValueError("分页参数无效。")
    return int(value)


def sample_filters(args: dict[str, str], sets: dict) -> tuple[str, list[str]]:
    """Allowlist column names and bind all user-supplied values."""
    split = args.pop("split", "train")
    if split not in sets:
        raise ValueError("请选择有效数据集。")
    clause, values = ["split=?"], [split]
    part = args.pop("part", "")
    if part:
        if part not in sets[split]:
            raise ValueError("请选择当前数据集里的来源。")
        clause.append("part=?")
        values.append(part)
    for key in ("method", "grade", "form", "result", "family"):
        if key in args:
            clause.append(key + "=?")
            values.append(args.pop(key))
    for field in ("task", "label"):
        if field in args:
            clause.append(f"json_extract(payload,'$.{field}')=?")
            values.append(args.pop(field))
    if "review" in args:
        value = args.pop("review")
        if value == "pending":
            clause.append("json_extract(payload,'$.review') IS NULL")
        elif value == "done":
            clause.append("json_extract(payload,'$.review') IS NOT NULL")
        else:
            clause.append("json_extract(payload,'$.review')=?")
            values.append(value)
    if "pattern" in args:
        clause.append(
            "EXISTS(SELECT 1 FROM json_each(samples.payload,'$.patterns') p WHERE p.value=?)"
        )
        values.append(args.pop("pattern"))
    if "topic" in args:
        topic = args.pop("topic")
        if topic == "empty":
            clause.append("topic=''")
        elif topic in (*CATS, "综合"):
            clause.append("instr(topic,?)>0")
            values.append(topic)
        else:
            raise ValueError("话题无效。")
    if "q" in args:
        clause.append("instr(search,?)>0")
        values.append(searchable(args.pop("q")))
    if "length" in args:
        choices = {"one": "turns=1", "many": "turns>1", "long": "turns>=4"}
        length = args.pop("length")
        if length not in choices:
            raise ValueError("对话轮次无效。")
        clause.append(choices[length])
    if args:
        raise ValueError("不支持的筛选条件。")
    return " FROM samples WHERE " + " AND ".join(clause), values


def samples(db: sqlite3.Connection, args: dict[str, str]) -> dict:
    number = integer(args.pop("page", "1"), minimum=1)
    sets = json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])["sets"]
    attached = observations.attach(db)
    condition = observations.constraint(args)
    if condition and not attached:
        raise ValueError("尚未安装对比结果。")
    sql, values = sample_filters(args, sets)
    if condition:
        sql += " AND " + condition
    total = db.execute("SELECT count(*)" + sql, values).fetchone()[0]
    pages = math.ceil(total / PAGE)
    page = min(number, max(1, pages))
    result = db.execute(
        "SELECT payload" + sql + " ORDER BY seq LIMIT ? OFFSET ?",
        [*values, PAGE, (page - 1) * PAGE],
    )
    rows = [json.loads(row[0]) for row in result]
    if attached:
        observations.annotate(db, rows)
    return {
        "total": total,
        "rows": rows,
        "page": page,
        "pages": pages,
        "size": PAGE,
    }


def examples(db: sqlite3.Connection, args: dict[str, str]) -> dict | list:
    # The compact navigation index contains IDs, labels, and a short preview.
    # Full transcripts and per-category probabilities stay on disk until selected.
    if not args:
        return json.loads(db.execute("SELECT payload FROM replayindex").fetchone()[0])
    if set(args) != {"seq"}:
        raise ValueError("缺少样本序号。")
    item = db.execute("SELECT payload FROM replay WHERE seq=?", (integer(args["seq"]),)).fetchone()
    if item is None:
        raise ValueError("样本序号无效。")
    return json.loads(item[0])


def query(path: str, qs: str = "", *, database: Path | None = None) -> dict | list:
    args = parameters(qs)
    with closing(connect(database)) as db:
        if path == "/api/draw":
            from yujing.web.draw import draw

            return draw(db, args)
        if path == "/api/examples":
            return examples(db, args)
        if path == "/api/catalog/meta":
            return json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])
        if path == "/api/catalog":
            return samples(db, args)
        raise ValueError("未知数据表。")
