"""Round-trip V2 labels and message hashes through the pinned upstream records."""

import csv
import json
from collections import Counter
from contextlib import closing

from yujing.benchmark.dataset import HOME
from yujing.curation.candidates import candidate_sources
from yujing.curation.holdout import test_sources
from yujing.curation.public import PUBLIC
from yujing.curation.sources import verify
from yujing.datasets.schema import SHARE, connect_readonly, fingerprint
from yujing.files import dump


def report():
    verify(download=False)
    with closing(connect_readonly(SHARE)) as db:
        needed = {
            uid: (json.loads(payload), sha)
            for uid, payload, sha in db.execute(
                """SELECT s.id,s.payload,f.body FROM samples s JOIN frozen f USING(id)
               WHERE s.split IN ('nextdev','holdout','special','nexttrain')"""
            )
        }
        old = {
            int(uid[5:]): json.loads(payload)["truth"]
            for uid, payload in db.execute(
                "SELECT id,payload FROM samples WHERE part='cold' AND split='train'"
            )
        }
    counts = Counter()
    issues = Counter()
    for generator in (candidate_sources(), test_sources()):
        for entry in generator:
            if entry.uid not in needed:
                continue
            stored, sha = needed.pop(entry.uid)
            counts[stored["split"]] += 1
            for name in ("category", "truth", "label", "task"):
                if getattr(entry, name) != stored[name]:
                    issues[stored["set"] + "." + name] += 1
            if entry.group != stored["family"]:
                issues[stored["set"] + ".group"] += 1
            if fingerprint("\n".join(entry.turns)) != sha:
                issues[stored["set"] + ".body"] += 1
    with (PUBLIC / "cold/train.csv").open(encoding="utf-8-sig", newline="") as stream:
        for i, row in enumerate(csv.DictReader(stream), 1):
            if i in old:
                if old.pop(i) != (row["label"] == "1") or row["split"] != "train":
                    issues["cold.label"] += 1
                counts["cold"] += 1
    result = {
        "verified": dict(counts),
        "mismatches": dict(issues),
        "missing": len(needed) + len(old),
    }
    print(result)
    if issues or needed or old:
        raise ValueError("原始来源与冻结记录不一致。")
    dump(result, HOME / "sources.json")


if __name__ == "__main__":
    report()
