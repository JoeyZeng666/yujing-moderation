"""Validation for product-specific chat sheets in the same private workbook."""

from __future__ import annotations

import re
import sqlite3

from yujing.curation.language import cues
from yujing.datasets.schema import (
    BUSINESS,
    REVIEW_OPTIONS,
    compact,
    fingerprint,
    normalized_text,
    search_text,
)
from yujing.domain.decisions import label
from yujing.domain.policy import CATS
from yujing.domain.text import parse

REQUIRED = {"样本编号", "组号", "对话内容", *CATS}
OPTIONAL = {"复核意见", "备注", "信息不足"}
ALLOWED = {"无关", "仅相关", "P0", "P1", "P2"}
IDENTIFIER = re.compile(r"[\w.-]{1,80}")


def note_fields(values: dict) -> dict[str, str]:
    review = str(values.get("复核意见") or "").strip()
    if review and review not in REVIEW_OPTIONS:
        raise ValueError("复核意见请使用下拉框中的选项。")
    memo = values.get("备注")
    memo = "" if memo is None else str(memo).strip()
    if len(memo) > 2000:
        raise ValueError("备注超过 2,000 字。")
    return {k: v for k, v in (("review", review), ("memo", memo)) if v}


def identifier(value, title):
    code = str(value).strip() if value is not None else ""
    if not IDENTIFIER.fullmatch(code):
        raise ValueError(f"{title}应为 1 到 80 个汉字、字母、数字、点、下划线或短横线。")
    return code


def business_row(sheet: str, position: int, fields: dict) -> dict:
    """Blank labels stay unknown. Only explicitly labeled rows can enter fitting."""
    uid = identifier(fields.get("样本编号"), "样本编号")
    family = identifier(fields.get("组号"), "组号")
    turns = parse(fields.get("对话内容"))
    stated = {k: str(fields[k] or "").strip() for k in CATS}
    for key, value in stated.items():
        if value and value not in ALLOWED:
            raise ValueError(f"{key}只接受无关、仅相关、P0、P1、P2 或留空。")
    missing = str(fields.get("信息不足") or "").strip()
    if missing not in ("", "是", "否"):
        raise ValueError("信息不足只接受是、否或留空。")
    row = {
        "id": uid,
        "split": BUSINESS[sheet],
        "set": BUSINESS[sheet],
        "turns": turns,
        "count": len(turns),
        "patterns": cues("\n".join(line.partition("：")[2] for line in turns)),
        "topics": [k for k, v in stated.items() if v and v != "无关"],
        "risks": {k: v for k, v in stated.items() if v.startswith("P")},
        "uncertain": missing == "是",
        "family": family,
        "source": sheet + " · Excel",
        "excel_row": position,
        "text_sha256": fingerprint("\n".join(turns)),
        "annotations": stated,
        **note_fields(fields),
    }
    complete = all(stated.values())
    row["grade"] = label(row) if complete else "UNLABELED"
    if not complete:
        row["label"] = "尚未标齐"
    return row


def insert(db: sqlite3.Connection, row: dict) -> None:
    """Reject reuse of a conversation, message body or related scenario across partitions."""
    norm = fingerprint(normalized_text(row["turns"]))
    if db.execute("SELECT 1 FROM samples WHERE id=?", (row["id"],)).fetchone():
        raise ValueError("样本编号已存在。")
    if db.execute("SELECT 1 FROM frozen WHERE normalized=?", (norm,)).fetchone():
        raise ValueError("正文与基准样本重复。")
    if db.execute("SELECT 1 FROM additions WHERE normalized=?", (norm,)).fetchone():
        raise ValueError("正文与其他业务样本重复。")
    if db.execute(
        "SELECT 1 FROM samples WHERE family=? AND split<>?", (row["family"], row["split"])
    ).fetchone():
        raise ValueError("同一组号不能跨分区，请将整组放到同一张工作表。")
    db.execute("INSERT INTO additions VALUES (?,?)", (norm, row["id"]))
    db.execute(
        """INSERT INTO samples(id, split, part, grade, topic, method, form, turns, family,
                               result, search, payload)
           VALUES (?, ?, ?, ?, ?, '', '', ?, ?, 'unscored', ?, ?)""",
        (
            row["id"],
            row["split"],
            row["set"],
            row["grade"],
            " ".join(row["topics"]),
            row["count"],
            row["family"],
            search_text(row),
            compact(row),
        ),
    )
