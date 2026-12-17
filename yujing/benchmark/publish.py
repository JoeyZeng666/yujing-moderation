"""Join the sealed local decisions with TMS receipts. Publish numbers and IDs only."""

from __future__ import annotations

import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from yujing.benchmark.choose import LOCK, verify_lock
from yujing.benchmark.cloud import LEDGER, SCOPES
from yujing.benchmark.cpu_check import verify_cpu
from yujing.benchmark.dataset import HOME, read
from yujing.benchmark.install import manifest
from yujing.benchmark.metrics import PRIMARY, compare_all, flag, gold
from yujing.benchmark.predict import verified_predictions
from yujing.benchmark.quality import MEMBERS
from yujing.benchmark.receipts import verify
from yujing.benchmark.selection import fold
from yujing.datasets.schema import check_reference, compact, connect_readonly
from yujing.domain.policy import CATS
from yujing.files import digest, dump, loads
from yujing.inference.release import decision, display_name
from yujing.paths import DATA, OUT

OBSERVATIONS = DATA / "observations.sqlite3"
REPORT = OUT / "view/competition.json"
SUMMARY = OUT / "腾讯云对比.csv"
SYSTEMS = ("before", "tencent", "after", "block", "low_fp")


def compressed(values, cut, turns):
    out = decision(values.tolist(), turns, cut, "")
    cats = out["categories"]
    return {
        "level": out["overall_level"],
        "flags": {c: cats[c]["level"] for c in CATS if cats[c]["level"]},
        "topics": [c for c in CATS if cats[c]["related"]],
        "scores": [cats[c]["risk_score"] for c in CATS],
    }


def join(winner):
    with closing(connect_readonly(LEDGER)) as db:
        cloud = {
            (k, sha): json.loads(value)
            for k, sha, value in db.execute(
                "SELECT uid,digest,outcome FROM calls WHERE status='ok'"
            )
        }
    splits = {}
    for split in SCOPES:
        rows = read(split)
        pre = verified_predictions("before", split, rows)
        post = verified_predictions("after", split, rows)
        risk = post[:, :4, 2:].sum(2).max(1)
        for i, row in enumerate(rows):
            key = (row["id"], row["digest"])
            if split == "webcheck" and key not in cloud:
                key = (row["parent"], row["digest"])
            reply = cloud[key]
            if (
                reply["suggestion"] not in ("Pass", "Review", "Block")
                or reply["region"] != "ap-guangzhou"
            ):
                raise ValueError("未识别的云端策略或建议。")
            row.update(
                before=compressed(pre[i], 0.5, row["turns"]),
                after=compressed(post[i], winner["threshold"], row["turns"]),
                low_fp=bool(risk[i] >= winner["strict"]),
                tencent={
                    k: reply[k] for k in ("suggestion", "label", "sub_label", "score", "details")
                },
            )
        splits[split] = rows
    return splits


def role(row):
    if row["split"] in ("nextdev", "dev"):
        if row["set"] == "tele":
            return "diagnostic"
        return "rank" if fold(row["family"]) else "threshold"
    if row["split"] == "holdout" and row["set"] in PRIMARY:
        return "primary"
    if row["split"] == "webcheck":
        return "uniform"
    return "supplement"


def record(row):
    purpose = role(row)
    payload = {
        "purpose": purpose,
        "truth": gold(row),
        "tencent": {k: row["tencent"][k] for k in ("suggestion", "label", "sub_label", "score")},
        "before": row["before"],
        "after": row["after"],
        "low_fp": row["low_fp"],
    }
    return (
        row["id"],
        row["split"],
        row["set"],
        purpose,
        gold(row),
        *(int(flag(row, k)) for k in SYSTEMS),
        compact(payload),
    )


def training_records():
    with closing(connect_readonly(MEMBERS)) as db:
        for uid, split, part, used, reason in db.execute(
            "SELECT uid,split,part,accepted,reason FROM membership ORDER BY uid"
        ):
            if used and part == "tele":
                used = False
                reason = "format_bias"
            purpose = "train" if used else "excluded"
            payload = {"purpose": purpose, "reason": reason}
            yield (uid, split, part, purpose, None, *([None] * len(SYSTEMS)), compact(payload))


def write_index(path, splits, lock_hash):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
        CREATE TABLE results(uid TEXT PRIMARY KEY,split TEXT,part TEXT,purpose TEXT,
          truth INTEGER,before INTEGER,tencent INTEGER,after INTEGER,block INTEGER,low_fp INTEGER,
          payload TEXT NOT NULL) WITHOUT ROWID;
        CREATE TABLE stamps(key TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
        """)
        insert = "INSERT INTO results VALUES(?,?,?,?,?,?,?,?,?,?,?)"
        db.executemany(insert, training_records())
        for data in splits.values():
            db.executemany(insert, (record(r) for r in data))
        db.executemany(
            "INSERT INTO stamps VALUES(?,?)",
            [("lock", lock_hash), ("reference", check_reference())],
        )
        db.execute("CREATE INDEX by_use ON results(purpose,split,part)")
        stats = dict(db.execute("SELECT purpose,count(*) FROM results GROUP BY purpose"))
        if stats["primary"] != 1898 or stats["train"] != 9542 or stats["uniform"] != 500:
            raise ValueError("候选、测试或复算数据规模不符。")
        return stats


def export_csv(metrics, path):
    labels = {
        "before": "原始 Kev",
        "after": "本机训练后",
        "tencent": "腾讯云 Review + Block",
        "block": "腾讯云仅 Block",
        "low_fp": "本机较高阈值",
    }
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.writer(f)
        out.writerow(
            [
                "分组",
                "系统",
                "样本",
                "准确率",
                "精确率",
                "召回率",
                "F1",
                "误报率",
                "真正",
                "真负",
                "误报",
                "漏报",
            ]
        )
        for k, data in metrics.items():
            if "low_fp" not in data or not isinstance(data["low_fp"], dict):
                continue
            for key in SYSTEMS:
                r = data[key]
                out.writerow(
                    [
                        k,
                        labels[key],
                        *[
                            r[n]
                            for n in (
                                "n",
                                "accuracy",
                                "precision",
                                "recall",
                                "f1",
                                "fpr",
                                "tp",
                                "tn",
                                "fp",
                                "fn",
                            )
                        ],
                    ]
                )


def publish():
    lock = verify_lock()
    coverage = verify()
    winner = lock["selected"]
    splits = join(winner)
    result = compare_all(splits)
    metadata = manifest(winner, digest(LOCK))
    quality = loads(HOME / "quality.json")
    sources = loads(HOME / "sources.json")
    selection = [
        {k: c[k] for k in ("name", "epoch", "score", "threshold", "prompt", "family")}
        for c in lock["candidates"]
    ]
    prompts = {
        k: v["raw"] for k, v in loads(HOME / "prompts.json").items() if k.startswith("before-")
    }
    with TemporaryDirectory(dir=DATA) as tmp:
        index = Path(tmp) / OBSERVATIONS.name
        purposes = write_index(index, splits, digest(LOCK))
        report = {
            "model": display_name(winner["family"]),
            "release": metadata,
            "cpu": verify_cpu(splits),
            "selection": selection,
            "rule": lock["rule"],
            "winner": {
                k: winner[k]
                for k in ("n", "n_train", "seconds", "peak_mib", "train_input", "config", "strict")
            },
            "prompts": prompts,
            "coverage": coverage,
            "quality": {
                "accepted": {k: v for k, v in quality["accepted"].items() if k != "tele"},
                "reasons": {**quality["reasons"], "format_bias": quality["accepted"]["tele"]},
                "sources": sources,
                "overlap": loads(HOME / "overlap.json"),
                "purposes": purposes,
                "shortcuts": loads(HOME / "shortcuts.json"),
            },
            "index_sha256": digest(index),
            "metrics": result,
        }
        proof = Path(tmp) / "selection.lock.json"
        proof.write_bytes(LOCK.read_bytes())
        snapshot = Path(tmp) / REPORT.name
        summary = Path(tmp) / SUMMARY.name
        dump(report, snapshot)
        export_csv(result, summary)
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        index.replace(OBSERVATIONS)
        summary.replace(SUMMARY)
        proof.replace(REPORT.with_name(proof.name))
        snapshot.replace(REPORT)
    for key in (
        "primary",
        "uniform",
        "social",
        "bully",
        "reply",
        "web",
        "uniform_web",
        "validation",
        "synthetic",
        "v1real",
    ):
        print(
            key,
            result[key]["n"],
            " ".join(
                f"{k}: {result[key][k]['accuracy']:.4f} +{result[key][k]['fp']} -{result[key][k]['fn']}"
                for k in SYSTEMS
            ),
            result[key].get("paired", {}),
        )
    print("摘要指纹", digest(REPORT))


if __name__ == "__main__":
    publish()
