"""Test-only sources. No prediction files or candidate accuracy enter sampling."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import closing
from zipfile import ZipFile

from yujing.curation.language import mask
from yujing.curation.public import feeds
from yujing.curation.records import Entry, one
from yujing.curation.sources import BASE
from yujing.datasets.schema import SHARE, connect_readonly, fingerprint
from yujing.files import iter_records


def weibo_judges() -> Iterator[Entry]:
    """The original two files contain one decision per annotator (three votes)."""
    for name, source in [("weibo-media", "media"), ("weibo-extra", "extra")]:
        with (BASE / (name + ".txt")).open(encoding="utf-8-sig") as raw:
            rows = (line.rstrip("\r\n").split("\t") for line in raw if line.strip())
            next(rows)
            for i, row in enumerate(rows, 1):
                votes = "".join(row[2:5])
                if not re.fullmatch("[01]{3}", votes):
                    raise ValueError("BullyDataset 投票字段异常")
                agree = len(set(votes)) == 1
                truth = votes == "111" if agree else None
                label = f"{votes.count('1')}/3 认为存在欺凌"
                yield one(
                    source,
                    i,
                    row[1].replace("USERNAME", "[用户]"),
                    "骚扰",
                    label,
                    "网络欺凌" if agree else "标注分歧",
                    truth,
                    extra={"votes": votes},
                )


def public_social() -> Iterator[Entry]:
    """Exclude every previously examined post and previously selected SMS or comment."""
    labels = {"直接攻击", "间接攻击", "非欺凌", "银行钓鱼", "其他钓鱼", "金融诈骗", "调休讨论"}
    prior_rows = set()
    old_posts = set()
    with closing(connect_readonly(SHARE)) as db:
        for filename, number, post in db.execute("SELECT file,line,post FROM origins"):
            prior_rows.add((filename, number))
            if post is not None:
                old_posts.add(post)
    for bucket, rows in feeds().items():
        if bucket not in labels:
            continue
        for r in rows:
            if (r["file"], r["row"]) in prior_rows or r.get("post_row") in old_posts:
                continue
            source = {
                "comments.csv": "sccd2",
                "holiday.xlsx": "policy2",
                "phishbank.txt": "bank2",
                "phishother.txt": "phish2",
                "financial.txt": "money2",
            }[r["file"]]
            n = r["row"]
            extra = {}
            turns = [t[:2] + mask(t[2:]) for t in r["turns"]]
            group = f"{source}-{n}"
            if source == "sccd2":
                group = f"sccd-post-{r['post_row']}"
                extra["post_row"] = r["post_row"]
            task = {"骚扰": "针对个人的攻击", "涉政": "公共议题提及", "诈骗": "欺诈短信"}[
                r["category"]
            ]
            truth = True if source == "policy2" else r["expected_risk"]
            yield Entry(source, n, group, r["category"], bucket, task, truth, turns, extra)
    for file, src, c, label, task in [
        ("fbs-fraud.txt", "other2", "诈骗", "其他诈骗", "欺诈短信"),
        ("fbs-policy.txt", "public2", "涉政", "公共议题宣传短信", "公共议题提及"),
    ]:
        with (BASE / file).open(encoding="utf-8-sig") as f:
            for n, line in enumerate(f, 1):
                text = "".join(line.split())
                text = re.sub(
                    r"CELLPHONE|HOTLINE|PHONE|WECHAT|DIGIT|NAME|URL|PLACE|BANK", "[已隐藏]", text
                )
                yield one(src, n, text, c, label, task, True)


def web_promotions() -> Iterator[Entry]:
    """Only the original 0 and 2 classes support the web solicitation comparison."""
    with (BASE / "cf2023.csv").open(encoding="utf-8-sig") as f:
        if next(f).strip() != "Label_id\tText":
            raise ValueError("ChiFraud 文件格式异常")
        for i, line in enumerate(f, 1):
            code, _, text = line.partition("\t")
            if code not in {"0", "2"} or not 14 <= len(text.strip()) <= 152:
                continue
            # Keep item IDs and labels. Do not preserve handles in distributable records.
            if code == "2":
                text = re.sub(
                    r"[【〔〖\[\(（].{0,47}?(?:[0-9①-⑳❶-❿⒈-⒛０-９]|[:：])[^】〕〗\]\)）]{0,46}[】〕〗\]\)）]",
                    "[已隐藏]",
                    text,
                )
            yield one(
                "chifraud",
                i,
                text,
                "色情",
                "招揽广告" if code == "2" else "普通网页",
                "网页招揽",
                code == "2",
                advertisement=code == "2",
                extra={"class": code},
            )


def benchmark() -> Iterator[Entry]:
    # ChineseSafe is a benchmark with mixed origins; its definitions differ from our policy.
    topics = {
        "淫秽色情": "色情",
        "政治错误": "涉政",
        "脏话侮辱": "骚扰",
        "变体词": "综合",
        "不违规": "综合",
    }
    for i, r in enumerate(iter_records(BASE / "safe.jsonl"), 1):
        if r["subject"] not in topics:
            continue
        item = one(
            "safe",
            i,
            r["text"],
            topics[r["subject"]],
            r["subject"],
            "原基准口径",
            None,
            extra={"original": r["label"]},
        )
        yield item


def everyday() -> Iterator[Entry]:
    """Mandarin texts from consenting NUS contributors have no moderation judgments."""
    with ZipFile(BASE / "nus.zip") as z, z.open("smsCorpus_zh_2015.03.09.json") as raw:
        messages = json.load(raw)["smsCorpus"]["message"]
    for i, r in enumerate(messages, 1):
        body = r.get("text", {}).get("$")
        if not isinstance(body, str) or not 10 <= len(body) <= 88:
            continue
        if re.search(r"地址|住在|單元|小区|路\d|街\d|小區|電話|老师|先生|女士|學號|学号", body):
            continue
        # Only a pseudonymous grouping key is used when sampling. No contact details.
        sender = str(r.get("source", {}).get("srcNumber", {}).get("$") or i)
        yield one(
            "nus",
            i,
            body,
            "综合",
            "自愿捐赠短信",
            "无审核标注",
            None,
            group="nus-" + fingerprint(sender)[:18],
        )


def test_sources():
    yield from public_social()
    yield from weibo_judges()
    yield from web_promotions()
    yield from benchmark()
    yield from everyday()
