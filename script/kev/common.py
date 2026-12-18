"""One layout for scripts and demo. No web service or ML imports here."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
MODELS = ROOT / "models"
TRAINING = DATA / "training"
RESULTS = DATA / "results"
BOOK = DATA / "审核数据集.xlsx"
WEIGHTS = MODELS / "trained" / "kev-chat.safetensors"
RELEASE = MODELS / "trained" / "adapter.json"
CATALOG = RESULTS / ("samples.private.sqlite3" if BOOK.is_file() else "samples.sqlite3")
REPORT = RESULTS / "report.json"
CATS = ("涉政", "色情", "骚扰", "诈骗")
GRADES = ("NONE", "RELATED", "P2", "P1", "P0")
RISK = frozenset(GRADES[2:])
STAGES = ("before", "after")


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def fingerprint(s: str) -> str:
    return hashlib.sha256(s.encode("utf8")).hexdigest()


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def read_json(path: Path):
    return json.loads(path.read_text("utf-8-sig"))


def write_json(path: Path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf8",
        newline="\n",
    )


def cutoffs(policy="dev"):
    if policy == "fixed":
        return dict.fromkeys(STAGES, 0.5)
    if policy != "dev":
        raise ValueError("门槛选项无效。")
    record = read_json(TRAINING / "final.lock")
    return {"before": record["baseline"]["threshold"], "after": record["winner"]["threshold"]}


def verify_manifest():
    manifest = MODELS / "sources.json"
    meta = read_json(RELEASE)
    if sha256(manifest) != meta["sources"]:
        raise ValueError("上游权重清单已更改。")
    return meta


def verify_models(*, base_only=False):
    meta = verify_manifest()
    manifest = MODELS / "sources.json"
    for relative, _, expected, size in read_json(manifest):
        p = ROOT / relative.replace("\\", "/")
        if (
            p.parent not in (MODELS / "kev", MODELS / "qwen")
            or not p.is_file()
            or p.stat().st_size != size
            or sha256(p) != expected
        ):
            raise ValueError(f"请核对底座文件 {p.name}。")
    if not base_only and sha256(WEIGHTS) != meta["sha256"]:
        raise ValueError("已选的 Kev 权重校验未通过。")
    return meta
