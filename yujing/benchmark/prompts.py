"""Compare instructions using only the two validation partitions."""

from __future__ import annotations

import time

import numpy as np

from yujing.benchmark.dataset import HOME, input_hash
from yujing.benchmark.quality import training_data


def batch_scores(engine, rows, fmt, *, chunk=96):
    import torch

    from yujing.inference.kev import logits_for

    scores = []
    start = time.monotonic()
    for i in range(0, len(rows), chunk):
        encoded = [part for r in rows[i : i + chunk] for part in fmt(r["turns"])]
        try:
            z = logits_for(engine.net, encoded, max_tokens=2816, max_rows=28)
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            z = logits_for(engine.net, encoded, max_tokens=1000, max_rows=10)
        if not torch.isfinite(z).all():
            raise RuntimeError("发现无效分值。")
        scores.append((z / engine.temp).softmax(-1).numpy())
        if i == 0 or (i // chunk) % 5 == 0 or i + chunk >= len(rows):
            print(
                f"  {min(i + chunk, len(rows))}/{len(rows)} · {time.monotonic() - start:.1f} 秒",
                flush=True,
            )
    return np.concatenate(scores)


def run():
    import torch

    from yujing.inference.kev import Engine, Format

    _, dev = training_data()
    folder = HOME / "prompt"
    folder.mkdir(exist_ok=True)
    print("验证样本", len(dev), "输入", input_hash(dev), flush=True)
    engine = Engine(device="cuda")
    for stage, kind in (
        ("before", "short"),
        ("after", "short"),
        ("before", "social"),
        ("before", "zh"),
    ):
        target = folder / f"{stage}-{kind}.npz"
        if target.exists():
            continue
        print(stage, kind, flush=True)
        engine.select(stage)
        fmt = Format(engine.tok, kind)
        scores = batch_scores(engine, dev, fmt)
        np.savez_compressed(target, p=scores, sha=input_hash(dev))
        print("峰值显存 MiB", round(torch.cuda.max_memory_allocated() / 2**20), flush=True)


if __name__ == "__main__":
    run()
