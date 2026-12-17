"""Optional, public-only snapshot export for offline file URLs."""

import json
import math
import sqlite3

from yujing.datasets.schema import OFFLINE, PAGE, SHEETS, compact


def write_js(name, x):
    OFFLINE.mkdir(exist_ok=True, parents=True)
    text = (
        compact(x).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    )
    (OFFLINE / (name + ".js")).write_text(
        "DataTab.accept(" + json.dumps(name) + "," + text + ");\n", encoding="utf8"
    )


def export_pages(db: sqlite3.Connection) -> tuple[dict, list]:
    """Stream the shareable database into page scripts without materializing full datasets."""
    meta = json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])
    if meta["source"] != "share" or meta["size"] != PAGE:
        raise ValueError("只能导出脱敏的公开索引。")
    from yujing.web import observations

    attached = observations.attach(db)
    for split in SHEETS:
        cursor = db.execute("SELECT payload FROM samples WHERE split=? ORDER BY seq", (split,))
        total = meta["stats"][split]
        for page in range(1, math.ceil(total / PAGE) + 1):
            rows = [json.loads(x) for (x,) in cursor.fetchmany(PAGE)]
            if len(rows) != min(PAGE, total - (page - 1) * PAGE):
                raise ValueError("索引条数与清单不符。")
            if any(row.get("public") and "turns" in row for row in rows):
                raise ValueError("第三方原文不能导出。")
            if attached:
                observations.annotate(db, rows)
            write_js(
                f"{split}-{page}",
                {
                    "total": total,
                    "rows": rows,
                    "page": page,
                    "pages": math.ceil(total / PAGE),
                    "size": PAGE,
                },
            )
        if cursor.fetchone():
            raise ValueError("索引条数超出清单。")
    replay = db.execute("SELECT payload FROM replay ORDER BY seq")
    page = 0
    while group := replay.fetchmany(PAGE):
        page += 1
        write_js(f"case-{page}", [json.loads(x) for (x,) in group])
    index = json.loads(db.execute("SELECT payload FROM replayindex").fetchone()[0])
    return meta, index
