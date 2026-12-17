"""Small, UTF-8-only helpers shared by the data pipeline and the web API."""

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dump(obj: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
        newline="\n",
    )


def loads(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def iter_records(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path.name} 第 {number} 行不是有效的 JSON。") from exc
            if not isinstance(row, dict):
                raise ValueError(f"{path.name} 第 {number} 行应是 JSON 对象。")
            yield row
