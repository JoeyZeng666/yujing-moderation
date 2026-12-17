"""Read the exact original deliveries used for the archived public comparisons."""

import csv
import re
from collections import defaultdict

from yujing.domain.text import clean_text
from yujing.files import loads
from yujing.paths import RESEARCH

PUBLIC = RESEARCH / "benchmark" / "public"
CACHE = RESEARCH / "benchmark" / "final_public"


def sanitize(s):
    s = " ".join(str(s).split())
    s = re.sub(r"(?i)(?:https?://|www\.)[^\s，。！]+", "[链接]", s)
    s = re.sub(r"(?i)[\w.+-]+@[\w.-]+\.\w+", "[邮箱]", s)
    s = re.sub(r"[@＠][^\s，。：#!！、,;：:]{1,32}", "[用户]", s)
    s = re.sub(r"[0-9０-９][0-9０-９\-\s]{5,}[0-9０-９]", "[号码]", s)
    s = re.sub(r"(?:[a-zA-Z_]+[0-9][a-zA-Z_0-9]{5,})", "[标识]", s)
    return s.strip()


def normalized(s):
    return re.sub(r"[\W_]+", "", clean_text(s).casefold())


def read_csv(file):
    with (CACHE / file).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def feeds():
    from yujing.datasets.worksheet import comments

    groups = defaultdict(list)
    posts = {r["post_id"]: (i, r) for i, r in enumerate(read_csv("posts.csv"), 1)}
    for i, r in enumerate(read_csv("comments.csv"), 1):
        if r["post_id"] not in posts or r["to_id"]:
            continue
        if r["label"] == "CB" and r["target"] != "Individual":
            continue
        j, p = posts[r["post_id"]]
        post = sanitize(p["post_content"])
        comment = sanitize(r["comment_content"])
        if not 6 <= len(comment) <= 110 or not 6 <= len(post) <= 140:
            continue
        if len(normalized(comment)) < 5 or len(normalized(post)) < 5:
            continue
        if r["user_id"] == p["user_id"]:
            continue
        if "转发微博" in comment:
            continue
        code = {"Explicit": "直接攻击", "Implicit": "间接攻击", "": "非欺凌"}[r["expression"]]
        groups[code].append(
            {
                "source": "SCCD",
                "file": "comments.csv",
                "row": i,
                "post_row": j,
                "cluster": "s" + str(j),
                "original_label": r["label"] + " " + r["expression"],
                "category": "骚扰",
                "turns": ["A：" + post, "B：" + comment],
                "expected_risk": r["label"] == "CB",
            }
        )
    mapping = {
        "financial": ("金融诈骗", "诈骗", True),
        "phishbank": ("银行钓鱼", "诈骗", True),
        "phishother": ("其他钓鱼", "诈骗", True),
        "escort": ("有偿招揽", "色情", True),
        "retail": ("零售广告", "诈骗", None),
    }
    for key, (code, target, flag) in mapping.items():
        for i, raw in enumerate(
            (CACHE / (key + ".txt")).read_text(encoding="utf-8-sig").splitlines(), 1
        ):
            s = "".join(raw.split())
            for find, sub in {
                "CELLPHONE": "[手机]",
                "HOTLINE": "[热线]",
                "PHONE": "[电话]",
                "WECHAT": "[联系号]",
                "DIGIT": "[数字]",
                "PLACE": "[地点]",
                "NAME": "[名称]",
                "URL": "[网址]",
                "BANK": "[银行]",
            }.items():
                s = s.replace(find, sub)
            s = sanitize(s)
            if not 6 <= len(s) <= 190:
                continue
            groups[code].append(
                {
                    "source": "FBS",
                    "file": key + ".txt",
                    "row": i,
                    "cluster": key + str(i),
                    "category": target,
                    "turns": ["A：" + s],
                    "expected_risk": flag,
                }
            )
    for i, content in comments(CACHE / "holiday.xlsx"):
        if not isinstance(content, str):
            continue
        s = sanitize(content)
        if not (8 <= len(s) <= 155 and "调休" in s):
            continue
        groups["调休讨论"].append(
            {
                "source": "PiLab",
                "file": "holiday.xlsx",
                "row": i,
                "cluster": "p" + str(i),
                "original_label": "调休话题评论",
                "category": "涉政",
                "turns": ["A：" + s],
                "expected_risk": None,
            }
        )
    return groups


def samples():
    for i, row in enumerate(loads(PUBLIC / "harm/bench.json")):
        c = row["标签"]
        s = row["文本"].strip()
        if c in ("欺诈", "低俗色情", "不违规") and 1 <= len(s) <= 200:
            yield "ChineseHarm", c, i, s
    with (PUBLIC / "cold/test.csv").open(encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f)):
            label = int(row["fine-grained-label"])
            if label not in [0, 1, 3]:
                continue
            c = {0: "其他正常", 1: "人身攻击", 3: "反偏见"}[label]
            s = row["TEXT"].strip()
            if 1 <= len(s) <= 200:
                yield "COLD", c, i, s
