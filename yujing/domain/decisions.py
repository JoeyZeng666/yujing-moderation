"""Encode supervision and turn classifier probabilities into a structured result."""

from .policy import CATS, GRADES


def target(row: dict) -> list[int]:
    return [
        GRADES.index(row["risks"][k]) if k in row["risks"] else int(k in row["topics"])
        for k in CATS
    ] + [int(row["uncertain"])]


def label(row: dict) -> str:
    return min(row["risks"].values(), default="UNKNOWN" if row["uncertain"] else "NONE")


def unpack(probs: list[list[float]]) -> dict:
    """Mutually exclusive outcomes for each category. Aggregate risk separately from topic."""
    cats = {}
    levels = []
    for c, v in zip(CATS, probs[:4]):
        risk = sum(v[2:])
        related = 1 - v[0] >= 0.5
        level = None
        if risk >= 0.5:
            level = GRADES[max((2, 3, 4), key=v.__getitem__)]
            levels.append(level)
            related = True
        cats[c] = {
            "related": related,
            "topic_score": round(1 - v[0], 6),
            "risk_score": round(risk, 6),
            "level": level,
            "outcome_scores": {key: round(float(s), 6) for key, s in zip(GRADES, v)},
        }
    unclear = probs[4][1] >= 0.5
    grade = min(levels, default="UNKNOWN" if unclear else "NONE")
    return {
        "overall_level": grade,
        "categories": cats,
        "context_uncertain": unclear,
        "uncertainty_score": round(probs[4][1], 6),
    }


def classify(probs: list[list[float]], turns: list[str]) -> dict:
    resp = unpack(probs)
    resp.update(target_turn=len(turns), speaker=turns[-1].split("：", 1)[0], turn_count=len(turns))
    return resp
