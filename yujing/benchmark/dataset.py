"""Read frozen, de-identified Excel records through the validated local index."""

from __future__ import annotations

import json
import re
from contextlib import closing
from pathlib import Path

from yujing.datasets.schema import LOCAL, compact, connect_readonly, fingerprint
from yujing.domain.text import parse
from yujing.paths import ROOT

HOME = ROOT / "runs" / "social-v2"
TRAIN = ("nexttrain", "train")
VALID = ("nextdev", "dev")
TEST = ("holdout", "special", "test", "real", "variants")
SIZES = {
    "nexttrain": 11783,
    "train": 3772,
    "nextdev": 1239,
    "dev": 514,
    "holdout": 2511,
    "special": 2046,
    "test": 512,
    "real": 1351,
    "variants": 400,
}
CONTACT = re.compile(
    r"(?i)(?:https?://|www\.)[^\s，。！？、\]]+|[\w.%+-]+@[a-z0-9.-]+\.\w+|(?<!\w)@[a-z0-9_\u4e00-\u9fff]{2,}"
)
DIGITS = re.compile(r"\d{7,}")


def safe_turns(turns: list[str]) -> list[str]:
    """Use only anonymous roles, never source-specific IDs, labels, comments or other fields."""
    aliases = {}
    result = []
    for line in turns:
        who, colon, body = line.partition("：")
        if not who or not colon:
            raise ValueError("工作表中有缺少发言人的记录。")
        role = aliases.setdefault(who, chr(65 + len(aliases)))
        body = DIGITS.sub("[号码]", CONTACT.sub("[已隐去]", body)).strip()
        result.append(role + "：" + body)
    return result


def content(turns: list[str]) -> str:
    if len(turns) == 1:
        return turns[0].partition("：")[2]
    return "\n".join(turns)


def read(split: str, path: Path = LOCAL) -> list[dict]:
    if split == "webcheck":
        from yujing.benchmark.webcheck import uniform_web

        return uniform_web()
    if split not in SIZES:
        raise ValueError("本轮不包含该分区。")
    result = []
    with closing(connect_readonly(path)) as db:
        cursor = db.execute(
            """SELECT s.payload,f.body FROM samples s JOIN frozen f USING(id)
                               WHERE s.split=? ORDER BY s.seq""",
            (split,),
        )
        for raw, sha in cursor:
            row = json.loads(raw)
            if row["split"] != split or fingerprint("\n".join(row.get("turns", []))) != sha:
                raise ValueError("正文与冻结指纹不符，请先同步工作簿。")
            for k in ("review", "memo", "before", "enhanced", "after"):
                row.pop(k, None)
            row["turns"] = safe_turns(row["turns"])
            text = content(row["turns"])
            parse(text)
            row["digest"] = fingerprint(text)
            result.append(row)
    if len(result) != SIZES[split] or len({r["id"] for r in result}) != len(result):
        raise ValueError(f"{split} 样本数量或编号有误。")
    return result


def input_hash(rows: list[dict]) -> str:
    return fingerprint(compact([[r["id"], r["digest"]] for r in rows]))
