"""Label-blind reprocessing of the same 500 web rows to audit a redaction artifact."""

from __future__ import annotations

import re

from yujing.curation.language import mask
from yujing.curation.sources import BASE
from yujing.datasets.schema import fingerprint
from yujing.domain.text import parse
from yujing.files import digest

PIN = "9775352b407d19080c963b54741404a477f9c44ea7bab42f1850bd84b703ba27"
BRACKETS = re.compile(
    r"[【〔〖\[\(（].{0,47}?(?:[0-9①-⑳❶-❿⒈-⒛０-９]|[:：])[^】〕〗\]\)）]{0,46}[】〕〗\]\)）]"
)
PLACEHOLDERS = re.compile(
    r"•+|\[(?:标识|已隐藏|号码|用户|链接|邮箱|数字|名称|地点|网址|联系号|联系方式|电话|手机|热线)\]"
)


def sanitize_web(text: str) -> str:
    """Identical transform for both classes. No label or source metadata in the signature."""
    masked = mask(BRACKETS.sub(" ", text), advertisement=True)
    masked = PLACEHOLDERS.sub(" ", masked)
    return " ".join(masked.split())


def uniform_web():
    from yujing.benchmark.dataset import content, read, safe_turns

    subset = [r for r in read("holdout") if r["set"] == "chifraud"]
    rows = {int(r["id"].rsplit("-", 1)[1]): r for r in subset}
    source = BASE / "cf2023.csv"
    if digest(source) != PIN:
        raise ValueError("ChiFraud 上游指纹不符。")
    out = {}
    with source.open(encoding="utf-8-sig") as stream:
        if next(stream).strip() != "Label_id\tText":
            raise ValueError("上游列错误。")
        for i, line in enumerate(stream, 1):
            if i not in rows:
                continue
            text = sanitize_web(line.partition("\t")[2].strip())
            turns = safe_turns(["A：" + text])
            body = content(turns)
            parse(body)
            if re.search(r"(?i)https?://|www\.|[\d]{5,}|[a-z]{5,}|@[a-z0-9]|已隐藏|•", body):
                raise ValueError("统一脱敏检查未通过。")
            item = rows[i]
            out[item["id"]] = {
                **item,
                "split": "webcheck",
                "id": "clean-" + item["id"],
                "parent": item["id"],
                "turns": turns,
                "digest": fingerprint(body),
            }
    if len(out) != 500:
        raise ValueError("网页样本数量变化。")
    return [out[r["id"]] for r in subset]
