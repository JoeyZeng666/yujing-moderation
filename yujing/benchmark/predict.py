"""Run the two locked systems. Generate prediction files without consulting labels."""

from __future__ import annotations

import argparse
import time

import numpy as np
import torch
from safetensors.torch import load_file

from yujing.benchmark.choose import LOCK, verify_lock
from yujing.benchmark.cloud import SCOPES
from yujing.benchmark.dataset import HOME, VALID, input_hash, read
from yujing.benchmark.encoder_files import BASE
from yujing.benchmark.prompts import batch_scores
from yujing.files import digest

FOLDER = HOME / "scores"


class Kev:
    def __init__(self, selected=None):
        from yujing.inference.kev import Format, activate, build

        tok, self.net, self.temp = build()
        if selected is not None:
            state = load_file(HOME / selected["name"] / "model.safetensors", device="cpu")
            activate(self.net, state)
        self.fmt = Format(tok, selected["prompt"] if selected else "short")

    def probabilities(self, rows):
        return batch_scores(self, rows, self.fmt, chunk=192)


class Mac:
    def __init__(self, selected):
        from yujing.inference.encoder import EncoderInput, SocialEncoder

        self.model = SocialEncoder(BASE)
        state = load_file(HOME / selected["name"] / "model.safetensors", device="cpu")
        self.model.load_state_dict(state, strict=True)
        self.model.eval().cuda()
        self.fmt = EncoderInput(BASE, selected["prompt"])

    def probabilities(self, rows):
        from yujing.benchmark.fit_encoder import evaluate
        from yujing.inference.encoder import decode

        data = [self.fmt(r["turns"]) for r in rows]
        return decode(evaluate(self.model, data)).numpy()


def verified_predictions(stage, split, rows):
    with np.load(FOLDER / f"{stage}-{split}.npz", allow_pickle=False) as data:
        if str(data["input"]) != input_hash(rows) or str(data["lock"]) != digest(LOCK):
            raise ValueError("输入或权重发生变化。")
        p = data["p"]
    if (
        p.shape != (len(rows), 5, 5)
        or not np.isfinite(p).all()
        or np.any(p < 0)
        or not np.allclose(p.sum(2), 1, atol=0.00001)
    ):
        raise ValueError("验收概率记录异常。")
    return p


def validation_scores(stage, lock):
    """Preserve the exact development scores used at selection, including rounding."""
    winner = lock["selected"]
    source = (
        HOME / "prompt" / "before-short.npz"
        if stage == "before"
        else HOME / winner["name"] / f"val-{winner['epoch']}.npz"
    )
    if digest(source) != lock["validation_scores"][stage]:
        raise ValueError("验证结果已改变。")
    combined = [r for key in VALID for r in read(key)]
    with np.load(source, allow_pickle=False) as data:
        if str(data["sha"]) != input_hash(combined) or str(data["sha"]) != lock["validation_input"]:
            raise ValueError("验证集顺序或指纹不一致。")
        p = data["p"]
    if len(p) != len(combined):
        raise ValueError("验证集预测不完整。")
    return {key: p[[r["split"] == key for r in combined]] for key in VALID}


def infer(stage):
    lock = verify_lock()
    selected = lock["selected"]
    FOLDER.mkdir(exist_ok=True)
    start = time.monotonic()
    engine = None
    cached = validation_scores(stage, lock)
    for split in SCOPES:
        rows = read(split)
        target = FOLDER / f"{stage}-{split}.npz"
        if not target.exists():
            print(
                "复用验证结果" if split in cached else "开始独立推理",
                stage,
                split,
                len(rows),
                flush=True,
            )
            if split not in cached and engine is None:
                if stage == "before":
                    engine = Kev()
                else:
                    engine = Mac(selected) if selected["family"] == "macbert" else Kev(selected)
            p = cached[split] if split in cached else engine.probabilities(rows)
            tmp = target.with_suffix(".pending.npz")
            np.savez_compressed(tmp, p=p, input=input_hash(rows), lock=digest(LOCK))
            tmp.replace(target)
        verified_predictions(stage, split, rows)
        print(
            "完成",
            stage,
            split,
            len(rows),
            "累计秒",
            round(time.monotonic() - start, 1),
            flush=True,
        )
    del engine
    torch.cuda.empty_cache()


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--stage", choices=("before", "after", "both"), default="both")
    opts = cli.parse_args()
    for name in ("after", "before") if opts.stage == "both" else (opts.stage,):
        infer(name)
