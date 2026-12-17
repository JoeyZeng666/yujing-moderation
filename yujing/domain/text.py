"""Parse a chat, standardize roles, and compute split signatures."""

import re
import unicodedata

from .policy import MAX_CHARS, MAX_TURNS


def clean_text(text: str) -> str:
    return unicodedata.normalize("NFKC", re.sub(r"[\u200b\u2060\ufeff]", "", text.strip()))


def parse(text: str) -> list[str]:
    """Accept A：text or other speaker names. Reject mixed markup instead of guessing roles."""
    if not isinstance(text, str):
        raise ValueError("请输入文本。")
    if len(text) > 1500:
        raise ValueError("输入过长，请缩短对话。")
    if not text.strip():
        raise ValueError("请输入一句话或一段对话。")
    if any(ord(c) < 32 and c not in "\n\r\t" or 0xD800 <= ord(c) <= 0xDFFF for c in text):
        raise ValueError("输入包含无效字符。")
    # Pasted "A: hello B: ok" should preserve roles, but never split ordinary URLs or timestamps.
    marker = r"(?:[A-Ha-h甲乙丙丁]|我|对方|用户[0-9]+)"
    if re.match(r"^\s*" + marker + r"\s*[:：]", text) and "\n" not in text.strip():
        text = re.sub(r"[ \t]+(?=" + marker + r"\s*[:：])", "\n", text.strip())
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) > MAX_TURNS:
        raise ValueError(f"请保留最近 {MAX_TURNS} 条以内的完整对话。")
    if sum(len(s) for s in lines) > MAX_CHARS:
        raise ValueError(f"请将对话缩短到 {MAX_CHARS} 字以内。")
    speakers = {}
    turns = []
    for i, line in enumerate(lines):
        m = re.match(r"^([^：:\s]{1,16})\s*[:：]\s*(.*)$", line)
        if (
            m
            and not m[2].startswith("//")
            and (
                len(lines) > 1
                or re.fullmatch(r"[A-Za-z]|我|对方|甲|乙|丙|他|她|用户\d+|小.{1,2}", m[1])
            )
        ):
            name, body = m[1], m[2].strip()
        elif len(lines) == 1:
            name, body = "A", line
        else:
            raise ValueError(f"第 {i + 1} 行缺少发言者，请使用「A：消息」或「昵称：消息」。")
        if not clean_text(body):
            raise ValueError(f"第 {i + 1} 行的消息为空。")
        if name not in speakers:
            if len(speakers) >= 8:
                raise ValueError("最多支持 8 位发言人。")
            speakers[name] = chr(65 + len(speakers))
        turns.append(name + "：" + body)
    return turns


def canonical(turns: list[str]) -> list[str]:
    """Use the same first-appearance role mapping for train, evaluation and new messages."""
    roles = {}
    seq = []
    for t in turns:
        who, what = t.split("：", 1)
        r = roles.setdefault(who, chr(65 + len(roles)))
        seq.append(r + "：" + clean_text(what))
    return seq


def signature(turns: list[str]) -> str:
    return "\n".join(re.sub(r"[\W_]+", "", s.casefold()) for s in canonical(turns))
