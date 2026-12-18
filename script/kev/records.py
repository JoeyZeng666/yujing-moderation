"""Workbook schema shared by training and the offline evaluator."""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .common import BOOK, CATS, DATA, RISK, compact, fingerprint, read_json, sha256

SHEETS = ("训练集", "验证集", "测试集")
FIELDS = (
    "样本编号",
    "对话内容",
    "来源",
    "用途",
    "参考标注",
    *CATS,
    "信息不足",
    "同组编号",
    "子集",
    "补充标注",
)
GRADES = {"无风险": "NONE", "信息不足": "UNKNOWN", "P0": "P0", "P1": "P1", "P2": "P2"}
BINARY = {"单项风险": True, "该项正常": False, "原标不违规": False}
CLASS_ID = {"无关": 0, "相关正常": 1, "P2": 2, "P1": 3, "P0": 4}
VALIDATION = {"定门槛", "选轮次", "通话诊断"}


@dataclass(frozen=True, slots=True)
class Sample:
    uid: str
    chat: str
    source: str
    use: str
    truth: str
    labels: tuple
    uncertain: bool
    family: str
    key: str
    note: str
    original_digest: str = ""

    @classmethod
    def from_cells(cls, values, original_digest=""):
        uid, chat, source, use, truth, *other = values
        labels = tuple(other[:4])
        unsure, family, key, note = other[4:]
        if not all((uid, chat or original_digest, source, use, truth, family, key)):
            raise ValueError(f"必要字段缺失 {uid}")
        if truth in GRADES:
            if not all(x in CLASS_ID for x in labels) or unsure not in {"是", "否"}:
                raise ValueError(f"缺少完整分级标注 {uid}")
            grade = min(
                (x for x in labels if x in RISK), default="UNKNOWN" if unsure == "是" else "NONE"
            )
            if grade != GRADES[truth]:
                raise ValueError(f"总等级和类别标注不符 {uid}")
        elif truth in BINARY:
            expected = "风险" if BINARY[truth] else "正常"
            qty = 2 if truth == "原标不违规" else 1
            if [x for x in labels if x] != [expected] * qty:
                raise ValueError(f"单项标注异常 {uid}")
        elif truth != "仅供观察" or any(labels):
            raise ValueError(f"未知标注 {uid}")
        return cls(
            uid,
            chat or "",
            source,
            use,
            truth,
            labels,
            unsure == "是",
            family,
            key,
            note or "",
            original_digest,
        )

    @property
    def turns(self):
        if not self.chat:
            raise ValueError(f"缺少原始对话 {self.uid}。公开清单仅用于复算指标。")
        return self.chat.split("\n")

    @property
    def digest(self):
        if not self.chat:
            return self.original_digest
        return fingerprint(self.chat if "\n" in self.chat else self.chat.partition("：")[2])

    @property
    def grade(self):
        return GRADES.get(self.truth)

    @property
    def gold(self):
        if self.grade in RISK:
            return True
        if self.grade == "NONE":
            return False
        return BINARY.get(self.truth)

    @property
    def category(self):
        if self.truth in ("单项风险", "该项正常"):
            return next(i for i, v in enumerate(self.labels) if v)
        return None

    def targets(self):
        if self.grade is None:
            if self.category is None:
                raise ValueError(f"记录不可用于监督 {self.uid}")
            return {self.category: 5 + int(self.gold)}
        return dict(enumerate([CLASS_ID[x] for x in self.labels] + [int(self.uncertain)]))


def input_hash(rows):
    return fingerprint(compact([[r.uid, r.digest] for r in rows]))


def public_sets(names):
    """Published rows have source digests, with dialogue only for project-authored samples."""
    files = dict(zip(SHEETS, ("train", "validation", "test"), strict=True))
    pins = read_json(DATA / "source/evidence.json")
    result, ids, families = [], set(), set()
    for name in names:
        path = f"splits/{files[name]}.csv"
        if sha256(DATA / path) != pins[path]:
            raise ValueError(f"公开清单校验失败 {name}")
        samples = []
        with (DATA / path).open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream)
            if next(reader) != [*FIELDS, "正文SHA256"]:
                raise ValueError("公开清单字段不符。")
            for values in reader:
                digest = values[-1]
                sample = Sample.from_cells([x or None for x in values[:-1]], digest)
                if not re.fullmatch("[0-9a-f]{64}", digest) or sample.digest != digest:
                    raise ValueError(f"文本摘要校验失败 {sample.uid}")
                if bool(sample.chat) != (sample.source == "项目合成"):
                    raise ValueError("公开清单的正文范围异常。")
                if sample.uid in ids or sample.family in families:
                    raise ValueError("公开清单编号重复或同一组跨集。")
                ids.add(sample.uid)
                samples.append(sample)
        families.update(s.family for s in samples)
        result.append(samples)
    return tuple(result)


def read_sets(names, book: Path = BOOK, *, verify=True):
    """A training caller requests two sheets and never opens the test worksheet."""
    if not names or not set(names) <= set(SHEETS):
        raise ValueError("未知的工作表。")
    if book == BOOK and not book.exists():
        return public_sets(names)
    import openpyxl

    pins = read_json(DATA / "source/rows.sha256.json") if verify else {}
    wb = openpyxl.load_workbook(book, read_only=True, data_only=False, keep_links=False)
    result = []
    seen_ids = set()
    families = set()
    try:
        for name in names:
            rows = wb[name].iter_rows(min_row=5, min_col=2, max_col=14, values_only=True)
            if next(rows) != FIELDS:
                raise ValueError(f"{name} 字段变动，请检查第 5 行。")
            values = list(rows)
            if verify and fingerprint(compact(values)) != pins[name]:
                raise ValueError(f"{name} 行、顺序或标签已变化，无法对应冻结结果。")
            samples = [Sample.from_cells(r) for r in values]
            ids = {r.uid for r in samples}
            groups = {r.family for r in samples}
            if len(ids) != len(samples) or seen_ids & ids or groups & families:
                raise ValueError(f"{name} 出现重复编号或跨集同组样本。")
            seen_ids.update(ids)
            families.update(groups)
            if name == "训练集" and any(s.use != "监督训练" for s in samples):
                raise ValueError("训练集用途异常。")
            if name == "验证集" and set(Counter(s.use for s in samples)) != VALIDATION:
                raise ValueError("验证用途缺失。")
            if name == "测试集" and any(s.use in VALIDATION | {"监督训练"} for s in samples):
                raise ValueError("测试集中出现开发样本。")
            result.append(samples)
    finally:
        wb.close()
    return tuple(result)
