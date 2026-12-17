"""Bounded Tencent benchmark. Calling requires explicit --send and a numeric limit.

A quota slot is committed before the network call. Unknown outcomes, timeouts and
retries consume slots. Store only IDs, text hashes and filtered service responses.
"""

from __future__ import annotations

import argparse
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Lock

from yujing.benchmark.dataset import HOME, TEST, VALID, content, input_hash, read
from yujing.datasets.schema import check_reference, compact, fingerprint
from yujing.files import digest
from yujing.paths import ROOT
from yujing.tencent import CloudError, Settings, moderate

MAX_ATTEMPTS = 12900
PRIOR_CALLS = 2
LEDGER = HOME / "tencent.sqlite3"
SCOPES = VALID + TEST + ("webcheck",)


class BudgetError(RuntimeError):
    pass


def interactive_count(db):
    value = db.execute("SELECT value FROM metadata WHERE key='interactive'").fetchone()
    return int(value[0]) if value else 0


def reserve_interactive(path: Path):
    """Protect the same project limit for later manual requests. Record no text or account data."""
    if not path.is_file():
        return
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        batch = db.execute("SELECT count(*) FROM calls").fetchone()[0]
        extra = interactive_count(db)
        if batch + extra + PRIOR_CALLS >= MAX_ATTEMPTS:
            raise BudgetError("已达到本次项目的腾讯云调用上限。")
        db.execute(
            "INSERT OR REPLACE INTO metadata(key,value) VALUES('interactive',?)", (str(extra + 1),)
        )


class Ledger:
    def __init__(self, path: Path, limit: int):
        if not 0 < limit <= MAX_ATTEMPTS - PRIOR_CALLS:
            raise BudgetError("调用预算超出上限。")
        self.path = path
        self.limit = limit
        self.lock = Lock()
        path.parent.mkdir(exist_ok=True, parents=True)
        with closing(self.open()) as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS calls(
                    n INTEGER PRIMARY KEY, split TEXT NOT NULL, uid TEXT NOT NULL,
                    digest TEXT NOT NULL, policy TEXT NOT NULL,
                    started INTEGER NOT NULL, status TEXT NOT NULL, outcome TEXT
                );
                CREATE INDEX IF NOT EXISTS lookup ON calls(uid,digest,policy);
                CREATE UNIQUE INDEX IF NOT EXISTS one_active ON calls(uid,digest,policy)
                    WHERE status IN ('ok','reserved');
                CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """)

    def open(self):
        return sqlite3.connect(self.path, timeout=10)

    def pin(self, key, value):
        with closing(self.open()) as db, db:
            db.execute("INSERT OR IGNORE INTO metadata VALUES(?,?)", (key, value))
            if db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()[0] != value:
                raise BudgetError("策略或样本清单变化，已停止以避免重复计费。")

    def reserve(self, split, uid, digest, policy):
        if split not in SCOPES:
            raise BudgetError("仅允许预先列出的验证与测试集。")
        with self.lock, closing(self.open()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT status FROM calls WHERE uid=? AND digest=? AND policy=?",
                (uid, digest, policy),
            ).fetchall()
            if any(item[0] in ("ok", "reserved") for item in previous):
                return None
            if len(previous) >= 3:
                raise BudgetError("这条记录已达到尝试上限。")
            used = db.execute("SELECT coalesce(max(n),0) FROM calls").fetchone()[0]
            if used >= self.limit or used + PRIOR_CALLS + interactive_count(db) >= MAX_ATTEMPTS:
                raise BudgetError("达到本轮调用上限。")
            db.execute(
                "INSERT INTO calls VALUES(?,?,?,?,?,?,?,NULL)",
                (used + 1, split, uid, digest, policy, int(time.time()), "reserved"),
            )
            return used + 1

    def finish(self, n, status, result):
        if status not in ("ok", "error"):
            raise ValueError("未定义的状态。")
        with self.lock, closing(self.open()) as db, db:
            changed = db.execute(
                "UPDATE calls SET status=?,outcome=? WHERE n=? AND status='reserved'",
                (status, compact(result), n),
            ).rowcount
            if changed != 1:
                raise BudgetError("调用记录状态异常。")

    def progress(self):
        with closing(self.open()) as db:
            return db.execute(
                "SELECT split,status,count(*) FROM calls GROUP BY split,status"
            ).fetchall()


def send_one(item, settings, policy, ledger):
    key, uid, digest, text = item
    if fingerprint(text) != digest:
        raise BudgetError("输入指纹不一致。")
    n = ledger.reserve(key, uid, digest, policy)
    if n is None:
        return "cached"
    try:
        result = moderate(text, settings)
    except CloudError as exc:
        ledger.finish(n, "error", {"message": str(exc)[:145]})
        return "error"
    ledger.finish(n, "ok", result)
    return "ok"


def main():
    parser = argparse.ArgumentParser(
        description="对冻结验证和测试材料运行一次腾讯云文本审核。默认只检查。"
    )
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--limit", type=int, help="累计请求上限，包含所有重试。")
    parser.add_argument("--workers", type=int, default=5, choices=range(1, 9))
    parser.add_argument("--splits", nargs="+", choices=SCOPES, default=VALID + TEST)
    args = parser.parse_args()
    if args.send and not args.limit:
        parser.error("真实调用需明确提供 --limit。")
    if len(set(args.splits)) != len(args.splits):
        parser.error("重复分区。")
    policy = Settings.load()
    sig = fingerprint(compact([policy.region, policy.policy, "TMS v20201229", "anonymous_v1"]))
    check_reference()
    jobs = []
    pins = {}
    for key in args.splits:
        rows = read(key)
        pins[key] = input_hash(rows)
        jobs.extend((key, r["id"], r["digest"], content(r["turns"])) for r in rows)
        print(key, len(rows), pins[key][:12], flush=True)
    print(
        "本次检查",
        len(jobs),
        "条，地域",
        policy.region,
        "策略",
        policy.policy or "默认",
        flush=True,
    )
    if not args.send:
        print("未发送。")
        return
    if not policy.available():
        raise RuntimeError("未配置云服务。")
    policy.credentials()
    ledger = Ledger(LEDGER, args.limit)
    ledger.pin("service", sig)
    ledger.pin("protocol", digest(ROOT / "docs/protocol-v2.md"))
    ledger.pin("addendum", digest(ROOT / "docs/protocol-webcheck.md"))
    for key, value in pins.items():
        ledger.pin(key, value)
    with closing(ledger.open()) as db:
        completed = {
            (r[0], r[1])
            for r in db.execute(
                "SELECT uid,digest FROM calls WHERE status='ok' AND policy=?", (sig,)
            )
        }
    original_inputs = {(uid, sha) for split, uid, sha, _ in jobs if split == "holdout"}
    jobs = [
        j
        for j in jobs
        if (j[1], j[2]) not in completed
        and not (
            j[0] == "webcheck"
            and (
                (j[1].removeprefix("clean-"), j[2]) in completed
                or (j[1].removeprefix("clean-"), j[2]) in original_inputs
            )
        )
    ]
    print("待请求", len(jobs), "累计上限", ledger.limit, flush=True)
    start = time.monotonic()
    done = errors = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for offset in range(0, len(jobs), args.workers):
            block = jobs[offset : offset + args.workers]
            futures = [pool.submit(send_one, j, policy, sig, ledger) for j in block]
            states = [f.result() for f in futures]
            done += states.count("ok")
            errors += states.count("error")
            if (
                offset == 0
                or offset // args.workers % 15 == 0
                or "error" in states
                or offset + len(block) >= len(jobs)
            ):
                print(
                    block[0][0],
                    "成功",
                    done,
                    "失败",
                    errors,
                    "本轮目标",
                    len(jobs),
                    "累计",
                    sum(x[2] for x in ledger.progress()),
                    "秒",
                    round(time.monotonic() - start),
                    flush=True,
                )
            if errors >= 8 or states.count("error") >= min(3, len(block)):
                raise BudgetError("出现多次错误，已停止。请检查本地记录。")
    print("审计", ledger.progress(), flush=True)


if __name__ == "__main__":
    main()
