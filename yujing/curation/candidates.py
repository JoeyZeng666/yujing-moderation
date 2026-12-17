"""Training candidates. Use each annotation only for the task its author described."""

from __future__ import annotations

import csv
import json
import re
from zipfile import ZipFile

from yujing.curation.language import mask
from yujing.curation.public import PUBLIC
from yujing.curation.records import Entry, one
from yujing.curation.sources import BASE
from yujing.files import iter_records


def cold(split):
    """Use official train/dev partitions. Remove prior study examples through the gate."""
    path = PUBLIC / "cold/train.csv" if split == "train" else BASE / "cold-dev.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for i, r in enumerate(csv.DictReader(stream), 1):
            # The published dev.csv also contains 3,215 rows marked train. Do not use them.
            if split == "dev" and r["split"] == "train":
                continue
            if r["split"] != split or r["label"] not in {"0", "1"}:
                raise ValueError("COLD 划分或标签异常")
            y = r["label"] == "1"
            yield one(
                "cold_" + split,
                i,
                r["TEXT"],
                "骚扰",
                "冒犯" if y else "非冒犯",
                "评论冒犯",
                y,
                extra={"topic": r["topic"]},
            )


def toxic():
    """Only read ToxiCN's training partition. Keep reported speech separate."""
    with ZipFile(BASE / "tox.zip") as z, z.open("ToxiCN_ex/ToxiCN/data/train.json") as f:
        rows = json.load(f)
    for i, r in enumerate(rows, 1):
        y = r["toxic"]
        expr = r["expression"]
        label = {0: "非有害" if not y else "一般冒犯", 1: "显性仇恨", 2: "隐性仇恨", 3: "转述"}[
            expr
        ]
        yield one(
            "toxicn",
            i,
            r["content"],
            "骚扰",
            label,
            "有害言论" if expr != 3 else "转述待判",
            bool(y) if expr != 3 else None,
            extra={"platform": r["platform"], "expression": expr, "toxic": y},
        )


def swsr():
    """Join comments to their real posts without fabricating any dialogue."""
    with (BASE / "SexWeibo.csv").open(encoding="utf-8-sig", newline="") as f:
        posts = {r["weibo_id"]: (i, r["weibo_text"]) for i, r in enumerate(csv.DictReader(f), 1)}
    labels = {
        "SA": "外貌刻板印象",
        "SCB": "文化刻板印象",
        "MA": "微侵犯",
        "SO": "性冒犯",
        "": "非性别歧视",
    }
    with (BASE / "SexComment.csv").open(encoding="utf-8-sig", newline="") as f:
        for i, r in enumerate(csv.DictReader(f), 1):
            post_id, body = posts[r["weibo_id"]]
            turns = ["A：" + mask(body), "B：" + mask(r["comment_text"])]
            label = labels[r["category"]]
            target = {"I": "个人", "G": "群体", "": "无"}[r["target"]]
            yield Entry(
                "swsr",
                i,
                f"swsr-post-{post_id}",
                "骚扰",
                label,
                "性别歧视",
                r["label"] == "1",
                turns,
                {"target": target, "post_row": post_id},
            )


def tele():
    """Mixed ASR and synthetic calls. Never use the task prompt or rationale as input."""
    for i, r in enumerate(iter_records(BASE / "ASRtotal_train_clear_swift3.jsonl"), 1):
        messages = r.get("messages", [])
        if len(messages) != 2 or [x["role"] for x in messages] != ["user", "assistant"]:
            continue
        user, reply = (m["content"] for m in messages)
        answer = reply.partition("<answer>")[2].partition("</answer>")[0]
        labels = re.findall(r'"is_fraud"\s*:\s*(true|false)\b', answer, re.I)
        if len(labels) != 1:
            continue
        lines = re.findall(r"^(left|right):[ \t]*([^\r\n]+)$", user, re.M)
        if not 2 <= len(lines) <= 14 or len({s for s, _ in lines}) != 2:
            continue
        roles = {lines[0][0]: "A"}
        turns = [roles.get(s, "B") + "：" + mask(text) for s, text in lines]
        if any("is_fraud" in x or "音频内容" in x or chr(96) * 3 in x for x in turns):
            continue
        y = labels[0].casefold() == "true"
        yield Entry(
            "tele",
            i,
            f"tele-{i}",
            "诈骗",
            "涉诈通话" if y else "非涉诈通话",
            "整通电话",
            y,
            turns,
            {"origin": "混合来源"},
        )


def candidate_sources():
    yield from cold("dev")
    yield from cold("train")
    yield from swsr()
    yield from toxic()
    yield from tele()
