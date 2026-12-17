"""Verify batch coverage without exposing test responses to model development."""

from collections import Counter
from contextlib import closing

from yujing.benchmark.cloud import LEDGER, MAX_ATTEMPTS, PRIOR_CALLS, SCOPES
from yujing.benchmark.dataset import HOME, input_hash, read
from yujing.datasets.schema import connect_readonly
from yujing.files import digest, dump
from yujing.paths import ROOT


def verify():
    with closing(connect_readonly(LEDGER)) as db:
        meta = dict(db.execute("SELECT * FROM metadata"))
        used = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        records = db.execute("""SELECT uid,digest,json_extract(outcome,'$.request_id'),
            json_extract(outcome,'$.elapsed_ms'),split FROM calls WHERE status='ok'""").fetchall()
        if used + PRIOR_CALLS > MAX_ATTEMPTS or len({r[2] for r in records}) != len(records):
            raise ValueError("预算或请求编号异常。")
        if meta["protocol"] != digest(ROOT / "docs/protocol-v2.md") or meta["addendum"] != digest(
            ROOT / "docs/protocol-webcheck.md"
        ):
            raise ValueError("评测方案已变化。")
    ids = {(t[0], t[1]) for t in records}
    coverage = {}
    reused = 0
    for split in SCOPES:
        rows = read(split)
        if input_hash(rows) != meta[split]:
            raise ValueError(f"{split} 输入指纹与调用时不符。")
        for r in rows:
            if (r["id"], r["digest"]) in ids:
                continue
            if split == "webcheck" and (r["parent"], r["digest"]) in ids:
                reused += 1
                continue
            raise ValueError(f"{split} 缺少对应输入的成功回执。")
        coverage[split] = len(rows)
    latencies = sorted(x[3] for x in records)
    return {
        "used": used,
        "prior": PRIOR_CALLS,
        "total": used + PRIOR_CALLS,
        "successful": len(records),
        "reused": reused,
        "coverage": coverage,
        "requests": dict(Counter(x[-1] for x in records)),
        "p50_ms": latencies[len(latencies) // 2],
        "p95_ms": latencies[int(len(latencies) * 0.95)],
        "protocol": meta["protocol"],
        "addendum": meta["addendum"],
    }


if __name__ == "__main__":
    info = verify()
    dump(info, HOME / "coverage.json")
    print(info)
