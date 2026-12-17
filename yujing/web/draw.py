"""A reproducible review deck. Return up to ten actual items with no model predictions."""

import json
import sqlite3

SIZE = 10
POOLS = {
    "all": ("holdout", "1"),
    "conversation": ("holdout", "turns>1"),
    "short": ("holdout", "turns=1"),
    "politics": ("holdout", "topic='涉政'"),
    "adult": ("holdout", "topic='色情'"),
    "abuse": ("holdout", "topic='骚扰'"),
    "fraud": ("holdout", "topic='诈骗'"),
    "slang": ("slang", "1"),
    "ambiguous": ("unlabeled", "1"),
}


def draw(db: sqlite3.Connection, args: dict) -> dict:
    pool = args.get("pool", "all")
    raw = args.get("round", "1")
    if (
        set(args) - {"round", "pool"}
        or pool not in POOLS
        or len(raw) > 4
        or not raw.isdecimal()
        or int(raw) < 1
    ):
        raise ValueError("抽样分组或轮次无效。")
    n = int(raw)
    split, condition = POOLS[pool]
    # Frozen partitions are already shuffled. Pin the stratified first ten in front of the deck.
    first = (
        json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])["head"]
        if pool == "all"
        else []
    )
    where = " FROM samples WHERE split=? AND " + condition
    total = db.execute("SELECT count(*)" + where, (split,)).fetchone()[0]
    rounds = (total + SIZE - 1) // SIZE
    if n > rounds:
        raise ValueError("当前分组没有更多样本。")
    if first and n == 1:
        rows = [
            json.loads(
                db.execute(
                    "SELECT payload FROM samples WHERE id=? AND split='holdout'", (uid,)
                ).fetchone()[0]
            )
            for uid in first
        ]
    else:
        offset = (n - 1) * SIZE - len(first)
        if first:
            where += " AND id NOT IN (" + ",".join("?" * len(first)) + ")"
        sql = "SELECT payload" + where + " ORDER BY seq LIMIT ? OFFSET ?"
        rows = [json.loads(r[0]) for r in db.execute(sql, [split, *first, SIZE, offset])]
    return {"pool": pool, "round": n, "total": total, "rounds": rounds, "rows": rows}
