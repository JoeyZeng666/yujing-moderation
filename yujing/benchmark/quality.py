"""Decontaminate training using only text and group identity from the held-out sets.

The accepted IDs never include a validation or test row. A complete scenario is
removed when one member conflicts. No classifier predictions enter this stage.
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from difflib import SequenceMatcher

from yujing.benchmark.dataset import HOME, TEST, TRAIN, VALID, input_hash, read
from yujing.datasets.schema import compact, fingerprint
from yujing.files import dump, loads

MANIFEST = HOME / "quality.json"
MEMBERS = HOME / "training.sqlite3"
GENERIC = re.compile(
    r"\[(?:已隐藏|已隐去|用户|号码|联系号|链接|标识|网址|电话|名称|地点|手机|银行|热线|数字|邮箱|片段|用户名|联系人|URL|PHONE|NAME)\]",
    re.I,
)
SYNTH = {
    "train",
    "train2",
    "train3",
    "dev",
    "challenge",
    "frozen",
    "longblind",
    "blind",
    "variants",
}


def norm(text):
    s = unicodedata.normalize("NFKC", GENERIC.sub("", text)).casefold()
    return "".join(c for c in s if c.isalnum())


def fields(row):
    lines = [norm(line.partition("：")[2]) for line in row["turns"]]
    return "".join(lines), lines[-1]


def grams(s):
    return {s[i : i + 3] for i in range(len(s) - 2)}


class Nearby:
    """Use a character trigram index for candidate retrieval, then check full sequences."""

    def __init__(self):
        self.sigs = []
        self.index = defaultdict(list)
        self.texts = []
        self.family = []
        self.exact = {}
        self.targets = {}

    def add(self, row):
        body, last = fields(row)
        key = len(self.texts)
        self.exact[body] = key
        if len(last) >= 7:
            self.targets[last] = key
        self.texts.append(body)
        self.family.append(row["family"])
        sig = grams(body) if len(body) >= 9 else set()
        self.sigs.append(len(sig))
        for gram in sig:
            self.index[gram].append(key)

    def match(self, row, *, same_pool=False):
        body, last = fields(row)
        if body in self.exact:
            return "exact"
        if not same_pool and last in self.targets:
            return "same_reply"
        if len(body) < 9:
            return None
        sig = grams(body)
        counts = Counter(i for g in sig for i in self.index.get(g, ()))
        for i, hits in counts.items():
            if self.family[i] == row["family"] and same_pool:
                continue
            if hits * 2 < 0.69 * (len(sig) + self.sigs[i]):
                continue
            other = self.texts[i]
            if min(len(body), len(other)) < 0.85 * max(len(body), len(other)):
                continue
            if SequenceMatcher(None, body, other, autojunk=False).ratio() >= 0.92:
                return "near"
        return None


def task(row):
    if row["set"] in SYNTH:
        return "full"
    if row["set"] == "tele":
        return "conversation_fraud"
    if row["set"] in {"cold", "cold_train", "cold_dev", "swsr", "toxicn"}:
        return "abuse_binary"
    raise ValueError("此数据没有训练映射。")


def audit():
    dev = [x for s in VALID for x in read(s)]
    locked = [x for s in (*TEST, "webcheck") for x in read(s)]
    candidates = [x for s in TRAIN for x in read(s)]
    if len({x["id"] for x in (candidates + locked + dev)}) != len(candidates) + len(locked) + len(
        dev
    ):
        raise ValueError("编号跨表重复。")
    checks = {}
    target_index = Nearby()
    for row in locked:
        target_index.add(row)
    devflags = {}
    for row in dev:
        if reason := target_index.match(row):
            devflags[row["id"]] = reason
    exclude_dev = {r["family"] for r in dev if r["id"] in devflags}
    used_dev = [r for r in dev if r["family"] not in exclude_dev]
    for row in dev:
        target_index.add(row)
    protected = {r["family"] for r in dev + locked}
    bad = {}
    heldout_hits = Counter()
    for row in candidates:
        reason = target_index.match(row)
        if row["family"] in protected:
            reason = "shared_group"
        if reason:
            heldout_hits[reason] += 1
            bad[row["family"]] = "protected_" + reason
        elif row["set"] == "toxicn":
            # Keep the research-only source available for inspection, not for this checkpoint.
            bad[row["family"]] = "rights_and_scope"
        elif row["set"] not in SYNTH and not isinstance(row.get("truth"), bool):
            bad[row["family"]] = "unlabeled"
        else:
            body, last = fields(row)
            if len(body) < 4 or len(set(body)) < 3 or (row["set"] == "swsr" and len(last) < 4):
                bad[row["family"]] = "low_information"
            if row["set"] == "tele" and (
                len(row["turns"]) < 3
                or any(
                    c in body for c in ("isfraud", "诈骗类型", "判定结果", "输出json", "给出答案")
                )
            ):
                bad[row["family"]] = "call_format"
            if row["set"] in SYNTH and not set(row["risks"]).issubset(row["topics"]):
                bad[row["family"]] = "conflicting_categories"
    # Keep contextual oppositions within one synthetic family even when two turns differ little.
    own = Nearby()
    for row in candidates:
        if row["family"] in bad:
            continue
        reason = own.match(row, same_pool=True)
        if reason:
            bad[row["family"]] = "training_" + reason
        else:
            own.add(row)
    selected = [r for r in candidates if r["family"] not in bad]
    if protected.intersection(r["family"] for r in selected):
        raise ValueError("同一情境不能跨表。")
    for split, data in [("train", candidates), ("validation", dev), ("test", locked)]:
        checks[split] = {
            "n": len(data),
            "groups": len({x["family"] for x in data}),
            "non_chinese": sum(
                not re.search(r"[\u3400-\u9fff]", "".join(x["turns"])) for x in data
            ),
            "short": sum(len(fields(x)[0]) < 6 for x in data),
            "input_hash": input_hash(data),
        }
    stats = {
        "checks": checks,
        "train_total": len(selected),
        "train_groups": len({x["family"] for x in selected}),
        "validation_usable": len(used_dev),
        "validation_exclusions": sorted(exclude_dev),
        "reasons": dict(Counter(bad[r["family"]] for r in candidates if r["family"] in bad)),
        "candidates": dict(Counter(r["set"] for r in candidates)),
        "accepted": dict(Counter(r["set"] for r in selected)),
        "tasks": dict(Counter(task(r) for r in selected)),
        "overlap_before": dict(heldout_hits),
        "train_hash": input_hash(selected),
        "dev_hash": input_hash(used_dev),
        "train_labels_sha": supervision_hash(selected),
        "dev_labels_sha": supervision_hash(used_dev),
    }
    HOME.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(MEMBERS)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS membership(uid TEXT PRIMARY KEY, split TEXT, part TEXT, accepted INTEGER, reason TEXT, digest TEXT)"
        )
        if db.execute("SELECT count(*) FROM membership").fetchone()[0]:
            raise ValueError("已有筛选记录，请勿覆盖。")
        db.executemany(
            "INSERT INTO membership VALUES(?,?,?,?,?,?)",
            [
                (
                    r["id"],
                    r["split"],
                    r["set"],
                    int(r["family"] not in bad),
                    bad.get(r["family"], task(r)),
                    r["digest"],
                )
                for r in candidates
            ],
        )
    dump(stats, MANIFEST)
    print(json.dumps(stats, ensure_ascii=False, indent=1))


def supervision_hash(rows):
    return fingerprint(
        compact(
            [
                [
                    x["id"],
                    task(x),
                    x.get("truth"),
                    x["topics"],
                    x["risks"],
                    x.get("uncertain", False),
                ]
                for x in rows
            ]
        )
    )


def training_data():
    """No calls to a test reader, no access to Tencent labels or files."""
    stats = loads(MANIFEST)
    with closing(sqlite3.connect(MEMBERS.as_uri() + "?mode=ro", uri=True)) as db:
        accepted = {r[0] for r in db.execute("SELECT uid FROM membership WHERE accepted=1")}
    train = [r for s in TRAIN for r in read(s) if r["id"] in accepted]
    dev = [r for s in VALID for r in read(s) if r["family"] not in stats["validation_exclusions"]]
    for name, data in (("train", train), ("dev", dev)):
        if (
            input_hash(data) != stats[name + "_hash"]
            or supervision_hash(data) != stats[name + "_labels_sha"]
        ):
            raise ValueError(f"{name} 文字或监督发生变化。")
    return train, dev


if __name__ == "__main__":
    audit()
