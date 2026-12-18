"""Compare the two adapters with one copy of the local Qwen backbone."""

from threading import Lock
from time import perf_counter

import torch
from safetensors.torch import load_file

from .common import CATS, GRADES, WEIGHTS, cutoffs, verify_models
from .metrics import check_scores, decisions
from .network import Format, activate, build, flat_logits, snapshot


def decision(p, threshold):
    result = decisions(p, threshold)
    categories = {}
    for j, name in enumerate(CATS):
        categories[name] = {
            "level": GRADES[int(result.levels[0, j])] if result.hits[0, j] else None,
            "related": bool(result.hits[0, j] or 1 - float(p[0, j, 0]) >= 0.5),
            "risk_score": round(float(result.scores[0, j]), 6),
        }
    return {
        "overall_level": str(result.grade[0]),
        "categories": categories,
        "uncertainty_score": round(float(p[0, 4, 1]), 6),
        "cutoff": threshold,
    }


class Predictor:
    def __init__(self, device="auto"):
        verify_models()
        if device == "auto":
            device = (
                "cuda" if torch.cuda.is_available() and torch.cuda.is_bf16_supported() else "cpu"
            )
        self.device = device
        tok, self.net, self.temp = build(device)
        self.fmt = Format(tok)
        self.states = {"before": snapshot(self.net), "after": load_file(WEIGHTS, device="cpu")}
        self.stage = "before"
        self.lock = Lock()
        self.cuts = {m: cutoffs(m) for m in ("dev", "fixed")}

    def activate(self, stage):
        if self.stage != stage:
            activate(self.net, self.states[stage])
            self.stage = stage

    @torch.inference_mode()
    def compare(self, turns):
        start = perf_counter()
        rows = self.fmt(turns)
        data = {"device": self.device, "turns": len(turns), "dev": {}, "fixed": {}}
        with self.lock:
            for stage in [self.stage, "before" if self.stage == "after" else "after"]:
                self.activate(stage)
                t0 = perf_counter()
                z = flat_logits(self.net, rows).cpu()
                p = (z / self.temp).softmax(-1).numpy()[None]
                check_scores(p, 1)
                ms = round((perf_counter() - t0) * 1000, 1)
                for mode, cuts in self.cuts.items():
                    data[mode][stage] = {**decision(p, cuts[stage]), "inference_ms": ms}
        data["elapsed_ms"] = round(1000 * (perf_counter() - start), 1)
        return data
