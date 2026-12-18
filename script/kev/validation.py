"""Exactly replay the original validation rule, excluding telephone diagnostics."""

import numpy as np

from .common import RISK, TRAINING, read_json
from .metrics import bands, binary, check_scores, decisions
from .records import VALIDATION, input_hash

WINDOW = np.round(np.arange(0.2, 0.801, 0.025), 4)


class Selection:
    def __init__(self, rows):
        if {r.use for r in rows} != VALIDATION:
            raise ValueError("只能用验证集选择阈值与轮次。")
        self.sha = input_hash(rows)
        self.source = np.array([r.key for r in rows])
        self.use = np.array([r.use for r in rows])
        self.y = np.array([bool(r.gold) for r in rows])
        self.risk = np.array([[x in RISK for x in r.labels] for r in rows])
        self.grade = np.array([r.grade or "PARTIAL" for r in rows])

    def _scores(self, pred, purpose):
        selected = self.use == purpose
        public = []
        for source in ("cold_dev", "swsr"):
            take = selected & (self.source == source)
            public.append(binary(self.y[take], pred.flags[take]))
        all_social = selected & (self.source == "dev")
        known = all_social & (self.grade != "UNKNOWN")
        macro = np.mean(
            [binary(self.risk[known, i], pred.hits[known, i])["f1"] or 0 for i in range(4)]
        )
        balanced = sum(r["balanced"] for r in public) / 2
        if purpose == "定门槛":
            exact = np.mean(pred.grade[all_social] == self.grade[all_social])
            specificity = min(1 - r["fpr"] for r in public)
            return float(0.55 * balanced + 0.2 * macro + 0.15 * exact + 0.1 * specificity)
        grades = bands(self.grade[known], pred.grade[known])
        return float(0.45 * balanced + 0.35 * grades["macro_f1"] + 0.2 * macro), grades

    def select(self, p):
        check_scores(p, len(self.y))
        _, _, threshold = max(
            (self._scores(decisions(p, float(t)), "定门槛"), -abs(0.5 - t), float(t))
            for t in WINDOW
        )
        score, grades = self._scores(decisions(p, threshold), "选轮次")
        return {"threshold": threshold, "kev_score": score, "rank_grades": grades}


def saved_scores(name, sha):
    with np.load(TRAINING / f"val-{name}.npz", allow_pickle=False) as data:
        if str(data["sha"]) != sha:
            raise ValueError("验证集输入或顺序与分值文件不一致。")
        return data["p"]


def replay(dev):
    judge = Selection(dev)
    final = read_json(TRAINING / "final.lock")
    history = read_json(TRAINING / "history.json")
    points = []
    for ref in [final["baseline"], *history]:
        epoch = ref.get("epoch") or "original"
        score = judge.select(saved_scores(epoch, judge.sha))
        if (
            abs(score["kev_score"] - ref.get("kev_score", ref.get("score"))) > 1e-10
            or score["threshold"] != ref["threshold"]
            or score["rank_grades"] != ref["rank_grades"]
        ):
            raise ValueError(f"验证记录无法复现 {epoch}。")
        points.append(
            {"epoch": epoch, "loss": ref.get("loss"), "seconds": ref.get("seconds"), **score}
        )
    best = max(points[1:], key=lambda p: p["kev_score"])
    if (
        best["epoch"] != final["winner"]["epoch"]
        or best["threshold"] != final["winner"]["threshold"]
    ):
        raise ValueError("复算后的最优轮次与冻结记录不符。")
    return points
