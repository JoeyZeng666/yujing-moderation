"""Serve one frozen validation winner. No training dependencies on the report path."""

from __future__ import annotations

from pathlib import Path

from yujing.domain.decisions import classify
from yujing.domain.policy import CATS
from yujing.files import digest, loads
from yujing.paths import MODELS, OUT

RELEASE = MODELS / "social-v2"
CONFIG = RELEASE / "release.json"
WEIGHT = RELEASE / "model.safetensors"


def display_name(family):
    return {"kev": "Kev · 0.8B", "macbert": "MacBERT · 103M"}[family]


def active():
    if not CONFIG.is_file():
        return None
    info = loads(CONFIG)
    report = OUT / "view/competition.json"
    if report.is_file() and info != loads(report)["release"]:
        raise RuntimeError("已安装权重与本轮报告不一致。")
    if (
        not WEIGHT.is_file()
        or not 0 < info["threshold"] < 1
        or info["family"] not in {"kev", "macbert"}
    ):
        raise RuntimeError("本机 V2 模型不完整。请检查权重和配置。")
    return info


def verify_release(folder: Path, info):
    if digest(folder / "model.safetensors") != info["sha256"]:
        raise ValueError("已安装的模型与选模指纹不一致。")
    for name, sha in info.get("files", {}).items():
        if (
            name
            not in {
                "config.json",
                "vocab.txt",
                "tokenizer.json",
                "tokenizer_config.json",
                "special_tokens_map.json",
            }
            or digest(folder / name) != sha
        ):
            raise ValueError("模型分词器与所选版本不一致。")


def decision(probs, turns, cut, model):
    """Express the selected odds cutoff as 0.5 without changing severity ordering."""
    adjusted = []
    original = []
    for scores in probs[:4]:
        raw = sum(scores[2:])
        original.append(raw)
        odds_shift = (1 - cut) / cut
        shifted = [*scores[:2], *(s * odds_shift for s in scores[2:])]
        total = sum(shifted)
        adjusted.append([x / total for x in shifted])
    adjusted.append(probs[4])
    result = classify(adjusted, turns)
    result.update(model=model, raw_threshold=cut)
    for cat, raw in zip(CATS, original):
        result["categories"][cat]["raw_risk_score"] = round(raw, 6)
    return result


class SelectedPair:
    def __init__(self, device, info):
        import torch
        from safetensors.torch import load_file

        from yujing.inference.kev import Format, build, snapshot

        self.device = device
        self.info = info
        tok, self.net, self.temp = build(device)
        self.base_prompt = Format(tok, "short")
        self.stage = "before"
        if info["family"] == "kev":
            verify_release(RELEASE, info)
            state = load_file(RELEASE / "model.safetensors", device="cpu")
            self.original = snapshot(self.net)
            self.after = state
            self.after_prompt = Format(tok, info["prompt"])
        else:
            from yujing.inference.single import LocalEncoder

            self.local = LocalEncoder(device)
        self.torch = torch

    def predict(self, stage, turns):
        if stage not in ("before", "after"):
            raise ValueError("模型分支无效。")
        from yujing.inference.kev import activate, logits_for, probabilities

        torch = self.torch
        with torch.inference_mode():
            if stage == "after" and self.info["family"] == "macbert":
                return self.local.predict(turns)
            if stage != self.stage:
                activate(self.net, self.original if stage == "before" else self.after)
                self.stage = stage
            fmt = self.base_prompt if stage == "before" else self.after_prompt
            data = probabilities(logits_for(self.net, fmt(turns)), self.temp)[0]
            cut = 0.5 if stage == "before" else self.info["threshold"]
            name = "原始 Kev · 0.8B" if stage == "before" else display_name(self.info["family"])
            return decision(data, turns, cut, name)
