"""Compare three disjoint decisions. A wrong P0/P1 assignment affects both levels."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

SYSTEMS = ("tencent", "after")
LEVELS = ("P0", "P1", "OTHER")
GRADES = ("P0", "P1", "P2", "NONE", "UNKNOWN")
CLOUD = {"Block": "P0", "Review": "P1", "Pass": "OTHER"}


def group(raw: str) -> str:
    if raw in CLOUD:
        return CLOUD[raw]
    if raw not in GRADES:
        raise ValueError("无法识别的等级。")
    return raw if raw in ("P0", "P1") else "OTHER"


@dataclass(frozen=True)
class Case:
    uid: str
    grade: str
    values: dict[str, str]
    reason: str = ""
    position: int = 0

    def included(self, omit_p2: bool = False) -> bool:
        return self.grade != "UNKNOWN" and not (omit_p2 and self.grade == "P2")


def ratio(value, total):
    """Undefined precision or recall must never be presented as a zero or 100%."""
    return value / total if total else None


def breakdown(matrix, level):
    """Derive one-vs-rest counts for a single label. Rows are references."""
    n = sum(sum(row.values()) for row in matrix.values())
    expected = sum(matrix[level].values())
    predicted = sum(matrix[k][level] for k in LEVELS)
    correct = matrix[level][level]
    extra = predicted - correct
    missed = expected - correct
    return {
        "expected": expected,
        "predicted": predicted,
        "correct": correct,
        "extra": extra,
        "missed": missed,
        "precision": ratio(correct, predicted),
        "recall": ratio(correct, expected),
        "fpr": ratio(extra, n - expected),
        "fnr": ratio(missed, expected),
        "accuracy": ratio(n - extra - missed, n),
    }


def distribution(rows, key):
    raw = Counter(row.values[key] for row in rows)
    labels = CLOUD if key == "tencent" else GRADES
    return {label: raw[label] for label in labels}


def summarize(cases, omit_p2=False):
    """Never exclude a prediction because the model was uncertain or marked P2."""
    rows = [r for r in cases if r.included(omit_p2)]
    reference = Counter(r.grade for r in cases)
    result = {
        "total": len(cases),
        "reference": {g: reference[g] for g in GRADES},
        "omitted": reference["P2"] if omit_p2 else 0,
        "n": len(rows),
        "systems": {},
    }
    for key in SYSTEMS:
        matrix = {k: dict.fromkeys(LEVELS, 0) for k in LEVELS}
        for row in rows:
            matrix[group(row.grade)][group(row.values[key])] += 1
        correct = sum(matrix[k][k] for k in LEVELS)
        result["systems"][key] = {
            "matrix": matrix,
            "levels": {k: breakdown(matrix, k) for k in LEVELS},
            "correct": correct,
            "accuracy": ratio(correct, len(rows)),
            "raw": distribution(rows, key),
            "unfiltered": distribution(cases, key),
        }
    return result


FILTERS = ("all", "expected", "predicted", "correct", "extra", "missed", "cell", "unknown")


def matches(row: Case, system, level, kind, column, omit):
    if kind == "unknown":
        return row.grade == "UNKNOWN"
    if not row.included(omit):
        return False
    expected = group(row.grade) == level
    predicted = group(row.values[system]) == level
    return {
        "all": True,
        "expected": expected,
        "predicted": predicted,
        "correct": expected and predicted,
        "extra": predicted and not expected,
        "missed": expected and not predicted,
        "cell": expected and group(row.values[system]) == column,
    }[kind]
