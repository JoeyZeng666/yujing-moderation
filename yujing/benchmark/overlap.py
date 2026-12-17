"""Report exact overlap including very short replies. This is a label-blind audit."""

from __future__ import annotations

from collections import defaultdict

from yujing.benchmark.dataset import HOME, TEST, read
from yujing.benchmark.metrics import PRIMARY
from yujing.benchmark.quality import fields, training_data
from yujing.files import dump


def report():
    train, validation = training_data()
    train = [x for x in train if x["set"] != "tele"]
    inputs = train + validation
    sources = defaultdict(list)
    bodies = set()
    families = set()
    for r in inputs:
        full, reply = fields(r)
        bodies.add(full)
        sources[reply].append(r["id"])
        families.add(r["family"])
    if {r["family"] for r in train} & {r["family"] for r in validation}:
        raise ValueError("验证与训练出现相同组号。")
    checks = {}
    for split in (*TEST, "webcheck", "primary"):
        rows = (
            read(split)
            if split != "primary"
            else [x for x in read("holdout") if x["set"] in PRIMARY]
        )
        keys = {fields(r)[0] for r in rows}
        current = {r["family"] for r in rows}
        repeated = [
            {"record": r["id"], "matches": sources[reply], "length": len(reply)}
            for r in rows
            if (reply := fields(r)[1]) in sources
        ]
        checks[split] = {
            "n": len(rows),
            "distinct": len(keys),
            "groups": len(current),
            "full_overlap": len(keys & bodies),
            "group_overlap": len(current & families),
            "reply_overlap": repeated,
        }
        if keys & bodies or current & families or any(v["length"] >= 7 for v in repeated):
            raise ValueError("与筛选阶段的保留集检查不符。")
    return checks


if __name__ == "__main__":
    result = report()
    dump(result, HOME / "overlap.json")
    print(result)
