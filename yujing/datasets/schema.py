"""One private workbook, a read-only published reference and a disposable page index."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import unicodedata
from pathlib import Path

from yujing.config import local_path, settings
from yujing.files import digest
from yujing.paths import DATA, OUT, ROOT

PAGE = 20
SHARE = DATA / "reference.sqlite3"
LOCAL = ROOT / ".cache" / "catalog.sqlite3"
OFFLINE = OUT / "数据页"
BOOK = DATA / "社交审核数据集.xlsx"
SHEETS = {
    "nexttrain": "训练集",
    "nextdev": "验证集",
    "holdout": "测试集",
    "special": "专项测试",
    "slang": "黑话与变体",
    "review": "候选复核",
    "unlabeled": "标注分歧与待标",
    "train": "历史训练",
    "dev": "历史验证",
    "test": "历史测试",
    "real": "公开验收",
    "variants": "改写对照",
    "augmentation": "格式增强",
    "diagnostic": "压力测试",
}
BUSINESS = {"业务训练": "custom_train", "业务验证": "custom_dev", "业务测试": "custom_test"}
PARTITIONS = ("holdout", "special", "unlabeled", "nexttrain", "nextdev", "review", "slang")
REVIEW_OPTIONS = ("标注合理", "标签存疑", "缺少上下文", "样本不自然", "脱敏不足", "其他")
# Changing the parser invalidates existing page caches without touching the workbook.
VERSION = 1


def workbook_path() -> Path:
    option = os.getenv("YUJING_WORKBOOK")
    if option:
        return local_path(option)
    if option := settings("excel").get("path"):
        path = local_path(option)
        if BOOK.exists() and BOOK.resolve() != path:
            raise ValueError("存在两份工作簿，请在 local.toml 核对 Excel 路径。")
        return path
    return BOOK


def check_reference(path: Path = SHARE) -> str:
    expected = path.with_suffix(".sha256").read_text(encoding="ascii").split()[0]
    if digest(path) != expected:
        raise ValueError("只读基准与已发布的校验值不一致，请恢复 data/reference.sqlite3。")
    return expected


def connect_readonly(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=1.5)
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA cache_size=-1024")
    return db


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def searchable(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold()


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalized_text(turns: list[str]) -> str:
    """Ignore speaker names and punctuation when checking complete conversations."""
    body = "".join(line.partition("：")[2] for line in turns)
    normal = "".join(c for c in searchable(body) if c.isalnum())
    return normal or searchable(body).strip()


def row_digest(fields: dict) -> str:
    """Round-trip through Excel's numeric precision. Exclude only the two review inputs."""
    protected = []
    for field, value in sorted(fields.items()):
        if field in {"复核意见", "备注"}:
            continue
        if isinstance(value, int | float):
            value = format(value, ".12g")
        elif isinstance(value, str):
            value = value.replace("\r\n", "\n")
        protected.append((field, value if value != "" else None))
    return fingerprint(compact(protected))


def search_text(row: dict) -> str:
    return searchable(
        " ".join(
            [
                row["id"],
                row["family"],
                row.get("label", ""),
                row["source"],
                row.get("task", ""),
                *row.get("patterns", []),
                *row.get("turns", []),
            ]
        )
    )
