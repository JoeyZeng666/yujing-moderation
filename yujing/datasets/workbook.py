"""Read the saved Excel file one row at a time. Never edit a user's workbook."""

from __future__ import annotations

import json
import os
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from yujing.datasets.business import OPTIONAL, REQUIRED, business_row, insert, note_fields
from yujing.datasets.schema import (
    BUSINESS,
    LOCAL,
    SHARE,
    SHEETS,
    VERSION,
    check_reference,
    compact,
    connect_readonly,
    fingerprint,
    row_digest,
    search_text,
    workbook_path,
)
from yujing.files import digest

_SYNC = Lock()


def _values(cells):
    for cell in cells:
        if cell.data_type in ("f", "e"):
            raise ValueError("数据区不接受公式或 Excel 错误值，请粘贴为值。")
    return [cell.value for cell in cells]


def sheet_rows(sheet, expected: list[str] | None):
    """The published tabs have titles. Product tabs use row 1 and ordinary named columns."""
    start = 5 if expected else 1
    if (sheet.max_column or 0) > 128 or (sheet.max_row or 0) > 200_000:
        raise ValueError(f"「{sheet.title}」请删除超出数据范围的空列或空行。")
    # A worksheet saved by a third party may have a stale dimension hint.
    sheet.reset_dimensions()
    reader = sheet.iter_rows(min_row=start)
    header = _values(next(reader, ()))
    names = {str(v).strip(): i for i, v in enumerate(header) if v is not None}
    if len(names) != sum(v is not None for v in header):
        raise ValueError(f"「{sheet.title}」的表头重复。")
    needed = set(expected) if expected else REQUIRED
    extra = set(names) - needed - (set() if expected else OPTIONAL)
    if not needed.issubset(names) or extra:
        wrong = "、".join(sorted(needed - names.keys())) or "有未定义的列"
        raise ValueError(f"「{sheet.title}」第 {start} 行表头不符，{wrong}。")
    for position, cells in enumerate(reader, start + 1):
        try:
            values = _values(cells)
            if not any(v is not None and v != "" for v in values):
                continue
            if any(
                v is not None and (i >= len(header) or header[i] is None)
                for i, v in enumerate(values)
            ):
                raise ValueError("存在没有列名的数据。")
            fields = {k: values[i] if i < len(values) else None for k, i in names.items()}
        except ValueError as e:
            raise ValueError(f"「{sheet.title}」第 {position} 行，{e}") from None
        yield position, fields


def restore_body(db, item, turns):
    item["turns"] = turns
    db.execute(
        "UPDATE samples SET search=?,payload=? WHERE id=?",
        (search_text(item), compact(item), item["id"]),
    )


def import_reference(db, split, position, fields):
    uid = fields["样本编号"]
    frozen = db.execute(
        """SELECT s.payload,f.body,f.row_hash FROM samples s JOIN frozen f USING(id)
           WHERE s.id=? AND s.split=?""",
        (uid, split),
    ).fetchone()
    if not frozen:
        raise ValueError("原始编号或分区不符。新增业务样本请另放在同一本的业务工作表。")
    payload, expected, signature = frozen
    row = json.loads(payload)
    if "excel_row" in row:
        raise ValueError("样本编号重复。")
    body = fields["对话内容（按发言顺序）"]
    if not isinstance(body, str) or fingerprint(body.replace("\r\n", "\n")) != expected:
        raise ValueError("冻结正文有变更。修订建议请写在备注中。")
    if row_digest(fields) != signature:
        raise ValueError("冻结字段有变更。原记录只允许修改复核意见和备注。")
    row.update(excel_row=position, **note_fields(fields))
    restore_body(db, row, body.replace("\r\n", "\n").split("\n"))
    return "review" in row


def read_book(db, book, meta: dict) -> dict:
    names = set(book.sheetnames)
    available = set(SHEETS.values()) & names
    if available and available != set(SHEETS.values()):
        raise ValueError("缺少原始分区工作表 " + "、".join(sorted(set(SHEETS.values()) - names)))
    if not available and not names.intersection(BUSINESS):
        raise ValueError("没有找到原始数据表或业务训练、业务验证、业务测试工作表。")
    counts = Counter()
    reviewed = Counter()
    for split, name in SHEETS.items():
        if name not in available:
            continue
        headers = json.loads(
            db.execute("SELECT names FROM headers WHERE sheet=?", (name,)).fetchone()[0]
        )
        for n, values in sheet_rows(book[name], headers):
            try:
                reviewed[split] += import_reference(db, split, n, values)
            except ValueError as error:
                raise ValueError(f"「{name}」第 {n} 行，{error}") from None
            counts[split] += 1
        if counts[split] != meta["stats"][split]:
            raise ValueError(f"「{name}」原始样本数不符，不能删除冻结记录。")

    db.execute("CREATE TABLE additions(normalized TEXT PRIMARY KEY, id TEXT UNIQUE)")
    for name, split in BUSINESS.items():
        if name not in names:
            continue
        for n, values in sheet_rows(book[name], None):
            try:
                row = business_row(name, n, values)
                insert(db, row)
            except ValueError as error:
                raise ValueError(f"「{name}」第 {n} 行，{error}") from None
            reviewed[split] += bool(row.get("review"))
            counts[split] += 1
        if counts[split]:
            meta["sheets"][split] = name
            meta["sets"][split] = [split]
            meta["label"][split] = name
            meta["counts"][split] = meta["stats"][split] = counts[split]
            meta["part_counts"][split] = {split: counts[split]}
    if not counts:
        raise ValueError("工作簿里没有数据。")
    meta["source"] = "local" if available else "mixed"
    return {"rows": sum(counts.values()), "reviewed": dict(reviewed), "version": VERSION}


def load_book(path: Path, db, meta):
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError:
        raise RuntimeError(
            "读取 Excel 需要先执行 python -m pip install -r requirements.txt。"
        ) from None
    if path.suffix.lower() != ".xlsx":
        raise ValueError("请使用 .xlsx 文件。")
    try:
        with ZipFile(path) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 512 * 1024 * 1024:
                raise ValueError("展开后的工作簿过大，请检查无用格式或图片。")
        with closing(
            load_workbook(path, read_only=True, data_only=False, keep_links=False)
        ) as book:
            return read_book(db, book, meta)
    except (BadZipFile, InvalidFileException, KeyError, ParseError, EOFError):
        raise ValueError("无法解析 Excel，请确认已完整保存为 .xlsx 格式。") from None


@contextmanager
def index_copy(source: Path, target: Path, *, dry_run: bool = False):
    """Publish a complete index or preserve the previous one, including on Windows."""
    if source.resolve() == target.resolve():
        raise ValueError("禁止覆盖只读基准。")
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".sqlite3", delete=False) as f:
        temp = Path(f.name)
    try:
        with closing(sqlite3.connect(temp)) as db:
            with closing(connect_readonly(source)) as reference:
                reference.backup(db)
            meta = json.loads(db.execute("SELECT payload FROM meta").fetchone()[0])
            with db:
                yield db, meta
                db.execute("UPDATE meta SET payload=?", (compact(meta),))
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("数据索引完整性检查失败。")
        if not dry_run:
            os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def sync(
    path: Path | None = None, *, reference: Path = SHARE, target: Path = LOCAL, check: bool = False
) -> dict:
    """Apply saved reviews, validate the release lock and rebuild only on file changes."""
    if not _SYNC.acquire(blocking=False):
        raise RuntimeError("正在同步 Excel，请等待上一次同步完成。")
    try:
        source = path or workbook_path()
        baseline = check_reference(reference)
        sha = digest(source)
        if not check and target.is_file():
            try:
                with closing(connect_readonly(target)) as db:
                    cached = json.loads(db.execute("SELECT payload FROM meta").fetchone()[0]).get(
                        "workbook", {}
                    )
                if (
                    cached.get("sha256") == sha
                    and cached.get("reference") == baseline
                    and cached.get("version") == VERSION
                ):
                    return cached
            except (sqlite3.Error, ValueError, TypeError):
                pass
        with index_copy(reference, target, dry_run=check) as (db, meta):
            status = load_book(source, db, meta)
            if digest(source) != sha:
                raise ValueError("读取期间 Excel 被重新保存，请再次同步。")
            status.update(name=source.name, sha256=sha, reference=baseline)
            meta["workbook"] = status
        return status
    finally:
        _SYNC.release()
