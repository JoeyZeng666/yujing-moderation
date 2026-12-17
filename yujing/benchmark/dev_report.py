"""Summaries of development data only, for tuning while test results remain sealed."""

import json
from contextlib import closing

from yujing.benchmark.cloud import LEDGER
from yujing.benchmark.dataset import HOME, VALID, read
from yujing.benchmark.metrics import binary, gold
from yujing.datasets.schema import connect_readonly
from yujing.files import loads


def cloud_scores():
    with closing(connect_readonly(LEDGER)) as db:
        service = {
            k: json.loads(v)
            for k, v in db.execute(
                "SELECT uid,outcome FROM calls WHERE split IN ('nextdev','dev') AND status='ok'"
            )
        }
    rows = [r for part in VALID for r in read(part) if gold(r) is not None]
    result = {}
    for key in ("public", "cold_dev", "swsr", "tele", "dev"):
        data = [
            r for r in rows if (r["split"] == "nextdev" if key == "public" else r["set"] == key)
        ]
        result[key] = binary(
            [gold(x) for x in data], [service[x["id"]]["suggestion"] != "Pass" for x in data]
        )
    return result


def brief(name, result):
    print(name, end=" ")
    for k in ("public", "cold_dev", "swsr", "tele", "social" if "social" in result else "dev"):
        print(k, f"{result[k]['accuracy']:.3f}", end=" ")
    stats = result["public"]
    print("误报", stats["fp"], "漏报", stats["fn"], "F1", round(stats["f1"], 3))


if __name__ == "__main__":
    brief("TMS", cloud_scores())
    for name, p in loads(HOME / "prompts.json").items():
        brief(name, p["raw"])
    for path in sorted(HOME.glob("*/selected.json")):
        s = loads(path)
        brief(f"{path.parent.name}@{s['epoch']} t={s['threshold']:.3f}", s["validation"])
