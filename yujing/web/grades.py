"""Read-only grade comparison. Human grades stay in the browser and loopback request."""

from __future__ import annotations

from urllib.parse import parse_qs

from yujing.evaluation.pilot import dialogue, select_ids
from yujing.evaluation.triage import FILTERS, LEVELS, SYSTEMS, matches
from yujing.evaluation.triage_data import SOURCES, for_scope
from yujing.evaluation.triage_report import comparisons, snapshot

PAGE = 10
ROUTES = ("/api/grades", "/api/grades/cases", "/api/grades/blind", "/api/grades/mine")


def parameters(query):
    if len(query) > 950:
        raise ValueError("分级查询参数过长。")
    fields = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=9)
    if any(len(v) != 1 or len(v[0]) > (300 if k == "votes" else 24) for k, v in fields.items()):
        raise ValueError("分级查询参数格式无效。")
    return {key: values[0] for key, values in fields.items()}


def paginate(rows, index):
    if not index.isdecimal() or len(index) > 4:
        raise ValueError("无效页码。")
    page = int(index)
    pages = (len(rows) + PAGE - 1) // PAGE
    if not 1 <= page <= max(1, pages):
        raise ValueError("页码超出范围。")
    start = (page - 1) * PAGE
    return {"page": page, "total": len(rows), "pages": pages, "size": PAGE}, rows[
        start : start + PAGE
    ]


def cases(db, args):
    scope = args.pop("scope", "dialogs")
    system = args.pop("system", "after")
    level = args.pop("level", "P0")
    column = args.pop("column", "P0")
    kind = args.pop("kind", "all")
    variant = args.pop("variant", "full")
    index = args.pop("page", "1")
    votes = args.pop("votes", "")
    if (
        args
        or system not in SYSTEMS
        or level not in LEVELS
        or column not in LEVELS
        or kind not in FILTERS
        or variant not in ("full", "omit")
    ):
        raise ValueError("无效的分级筛选项。")
    chosen = [
        r
        for r in for_scope(scope, votes)
        if matches(r, system, level, kind, column, variant == "omit")
    ]
    meta, page = paginate(chosen, index)
    meta["rows"] = [
        {
            "id": r.uid,
            "position": r.position,
            "grade": r.grade,
            "values": r.values,
            "reason": r.reason,
            "turns": dialogue(db, r.uid, SOURCES[scope]),
        }
        for r in page
    ]
    return meta


def query(db, path, query_string):
    args = parameters(query_string)
    if path == "/api/grades" and not args:
        available = db.execute("""
            SELECT json_type(payload,'$.turns')='array' FROM samples
            WHERE split='holdout' AND part='sccd2' LIMIT 1
        """).fetchone()
        return {**snapshot(), "canReview": bool(available and available[0])}
    if path == "/api/grades/cases":
        return cases(db, args)
    if path == "/api/grades/mine" and set(args) == {"votes"}:
        return comparisons(for_scope("mine", args["votes"]))
    if path == "/api/grades/blind" and not set(args) - {"page"}:
        # This endpoint deliberately has no access to the individual scores or pilot labels.
        ids = select_ids(db)
        meta, page = paginate(ids, args.get("page", "1"))
        start = (meta["page"] - 1) * PAGE
        meta["rows"] = [
            {"position": start + i, "turns": dialogue(db, uid)} for i, uid in enumerate(page, 1)
        ]
        if any(not row["turns"] for row in meta["rows"]):
            raise ValueError("需要本机脱敏正文才能盲评。")
        return meta
    raise ValueError("无效的分级查询。")
