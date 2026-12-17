"""Deterministic sample for the separate review pilot. No score or label inputs."""

from __future__ import annotations

from contextlib import closing

from yujing.benchmark.dataset import safe_turns
from yujing.datasets.schema import LOCAL, SHARE, connect_readonly, fingerprint

QUOTAS = {"media": 129, "extra": 86, "sccd2": 85}


def rank(uid):
    return fingerprint("review-pilot-v1/" + uid)


def select_ids(db):
    chosen = []
    for part, size in QUOTAS.items():
        cursor = db.execute("SELECT id FROM samples WHERE split='holdout' AND part=?", (part,))
        ids = sorted((uid for (uid,) in cursor), key=rank)
        if len(ids) < size:
            raise ValueError("抽样来源记录不足。")
        chosen.extend(ids[:size])
    return sorted(chosen, key=rank)


def dialogue(db, uid, split="holdout"):
    """Read only the segment verified against the frozen body digest."""
    import json

    source = db.execute(
        """SELECT json_extract(payload,'$.turns'),f.body
        FROM samples s JOIN frozen f USING(id) WHERE id=? AND split=?""",
        (uid, split),
    ).fetchone()
    if not source or not source[0]:
        return None
    turns = json.loads(source[0])
    if fingerprint("\n".join(turns)) != source[1]:
        raise ValueError("待评对话与冻结正文不符。")
    return safe_turns(turns)


def blind(start, size):
    with closing(connect_readonly(SHARE)) as db:
        ids = select_ids(db)
    with closing(connect_readonly(LOCAL)) as db:
        for position in range(start - 1, min(len(ids), start - 1 + size)):
            turns = dialogue(db, ids[position])
            if not turns:
                raise ValueError("请先在有权访问原始语料的本机还原索引。")
            print(position + 1, " | ".join(turns))


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser()
    cli.add_argument("start", type=int)
    cli.add_argument("--size", type=int, default=10)
    opts = cli.parse_args()
    if 1 <= opts.start <= sum(QUOTAS.values()) and 1 <= opts.size <= 50:
        blind(opts.start, opts.size)
    else:
        cli.error("请输入有效的起始号及每组 1 至 50 条。")
