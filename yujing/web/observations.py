"""Join V2 scores only for the page a viewer requested, never load a dataset into RAM."""

from __future__ import annotations

import json
import sqlite3

from yujing.paths import DATA

INDEX = DATA / "observations.sqlite3"

# These conditions are applied to the score index. No input from a client is interpolated.
FILTERS = {
    "train": "purpose='train'",
    "excluded": "purpose='excluded'",
    "threshold": "purpose='threshold'",
    "rank": "purpose='rank'",
    "diagnostic": "purpose='diagnostic'",
    "primary": "purpose='primary'",
    "supplement": "purpose='supplement'",
    "cloud_fn": "truth=1 AND tencent=0",
    "cloud_fp": "truth=0 AND tencent=1",
    "local_fn": "truth=1 AND after=0",
    "local_fp": "truth=0 AND after=1",
    "local_win": "after=truth AND tencent<>truth",
    "cloud_win": "tencent=truth AND after<>truth",
    "both_error": "after<>truth AND tencent<>truth",
    "differ": "after<>tencent",
}

SLICES = {
    "primary": "purpose='primary'",
    "social": "purpose='primary' AND part<>'chifraud'",
    "bully": "part IN ('extra','media')",
    "reply": "part='sccd2'",
    "web": "part='chifraud'",
    "uniform_web": "purpose='uniform'",
    "uniform": "(purpose='primary' AND part<>'chifraud') OR purpose='uniform'",
    "ranked_sources": "part IN ('cold_dev','swsr')",
    "v1real": "part='sccd'",
    "fraud": "part IN ('bank2','money2','other2')",
    "politics": "part IN ('policy2','public2')",
}


def attach(db: sqlite3.Connection) -> bool:
    if not INDEX.is_file():
        return False
    db.execute("ATTACH DATABASE ? AS bench", (INDEX.as_uri() + "?mode=ro",))
    return True


def constraint(args):
    terms = []
    for name, options in (("scope", SLICES), ("compare", FILTERS)):
        if name not in args:
            continue
        key = args.pop(name)
        if key not in options:
            raise ValueError("没有这个对比条件。")
        terms.append("(" + options[key] + ")")
    if not terms:
        return ""
    condition = " AND ".join(terms)
    if not any("purpose='uniform'" in t for t in terms):
        condition += " AND purpose<>'uniform'"
    # Uniform redactions reuse the 500 original Excel rows.
    return (
        """id IN (SELECT CASE WHEN purpose='uniform' THEN substr(uid,7) ELSE uid END
             FROM bench.results WHERE """
        + condition
        + ")"
    )


def annotate(db, rows):
    if not rows:
        return
    keys = {r["id"]: r for r in rows}
    ids = list(keys) + ["clean-" + uid for uid in keys]
    sql = (
        "SELECT uid,split,payload FROM bench.results WHERE uid IN ("
        + ",".join("?" for _ in ids)
        + ")"
    )
    for uid, split, raw in db.execute(sql, ids):
        if split == "webcheck":
            parent = keys.get(uid.removeprefix("clean-"))
            if parent and parent["split"] == "holdout":
                parent["uniform"] = json.loads(raw)
        elif uid in keys and keys[uid]["split"] == split:
            keys[uid]["v2"] = json.loads(raw)
