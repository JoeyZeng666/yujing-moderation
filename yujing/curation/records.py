"""Label scope is explicit: a comment-level annotation cannot stand for four P grades."""

from __future__ import annotations

from dataclasses import dataclass, field

from yujing.curation.language import mask


@dataclass
class Entry:
    source: str
    row: int
    group: str
    category: str
    label: str
    task: str
    truth: bool | None
    turns: list[str]
    extra: dict = field(default_factory=dict)

    @property
    def uid(self) -> str:
        return f"{self.source}-{self.row:07d}"


def one(
    source, n, text, category, label, task, truth, *, group=None, extra=None, advertisement=False
):
    body = mask(text, advertisement=advertisement)
    return Entry(
        source,
        n,
        group or f"{source}-{n}",
        category,
        label,
        task,
        truth,
        ["A：" + body],
        extra or {},
    )
