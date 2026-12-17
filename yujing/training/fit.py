"""Explicit, optional CUDA fitting. The demo never imports this module."""

import argparse
import math
import random
import re
import time

from yujing.domain.decisions import target, unpack
from yujing.evaluation.metrics import brief, summary, validation_utility
from yujing.files import digest, dump
from yujing.paths import ROOT
from yujing.training.data import prepare


def configure():
    parser = argparse.ArgumentParser(
        description="用业务训练表拟合，按业务验证表选模。不会覆盖演示权重。"
    )
    parser.add_argument("--run", required=True, help="新的实验名称")
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--lr", type=float, default=2.2e-5)
    parser.add_argument("--seed", type=int, default=3412)
    parser.add_argument("--top", type=int, choices=range(1, 25), default=14)
    parser.add_argument("--tokens", type=int, default=280)
    parser.add_argument("--max-rows", type=int, default=5)
    parser.add_argument("--update-rows", type=int, default=24)
    parser.add_argument("--negatives", type=float, default=0.56)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", args.run):
        parser.error("实验名只能含英文字母、数字、下划线和短横线。")
    if min(args.epochs, args.tokens, args.max_rows, args.update_rows) < 1 or not (
        0 < args.lr <= 1 and 0 < args.negatives <= 1
    ):
        parser.error("请检查轮数、学习率、采样比例或批量大小。")
    return args


def train(args):
    from yujing.tools.weights import assets

    run = ROOT / "runs" / args.run
    if run.exists():
        raise FileExistsError("请使用新的实验名称。")
    rows, dev, hashes = prepare()
    if not all(a.matches(check_digest=True) for a in assets()):
        raise ValueError("请先运行 python -m yujing fetch 校验并准备上游权重。")

    import torch
    import torch.nn.functional as F
    from safetensors.torch import save_file

    from yujing.inference.kev import (
        Format,
        batches,
        build,
        flat_logits,
        logits_for,
        probabilities,
        trainable,
    )

    if not torch.cuda.is_available():
        raise RuntimeError("该训练脚本需要 CUDA 环境。")
    run.mkdir(parents=True, exist_ok=False)
    rng = random.Random(args.seed)
    torch.manual_seed(args.seed)
    tok, net, t0 = build()
    variant = "short"
    fmt = Format(tok, variant)
    encoded = [part for r in dev for part in fmt(r["turns"])]

    def evaluate():
        decisions = [unpack(p) for p in probabilities(logits_for(net, encoded), t0)]
        return summary(dev, decisions)

    dump(evaluate(), run / "base_dev.json")
    params = trainable(net)
    for name, p in params.items():
        match = re.search(r"layers\.(\d+)\.", name)
        if match and int(match.group(1)) < 24 - args.top:
            p.requires_grad_(False)
    active = [p for p in params.values() if p.requires_grad]
    opt = torch.optim.AdamW(active, lr=args.lr, weight_decay=0.01, fused=True)
    data, y, keep = [], [], []
    for r in rows:
        features = fmt(r["turns"])
        data.extend(features)
        y.extend(target(r))
        keep.extend([args.negatives] * 4 + [min(1, args.negatives * 0.7)])
    assert len(data) == len(y)
    # Stratified by sequence length only within short, randomly shuffled windows.
    epochs = []
    for _ in range(args.epochs):
        indices = [i for i, k in enumerate(y) if k != 0 or rng.random() < keep[i]]
        if not indices:
            raise ValueError("本轮采样为空，请检查训练标签或负例采样率。")
        rng.shuffle(indices)
        parts = []
        for j in range(0, len(indices), 256):
            sub = sorted(indices[j : j + 256], key=lambda i: len(data[i][0]))
            parts.extend(batches(sub, data, args.tokens, args.max_rows))
        rng.shuffle(parts)
        epochs.append(parts)
    total = sum(len(ix) for parts in epochs for ix in parts)
    seen, step = 0, 0
    best = -1.0
    header = {
        "settings": vars(args),
        "variant": variant,
        "temperature": t0,
        **hashes,
        "n_tunable": sum(p.numel() for p in active),
        "n_total": sum(p.numel() for p in net.parameters()),
        "runtime": [torch.__version__, torch.cuda.get_device_name(0)],
        "temp_source": "published head.pt shared",
    }
    train_t0 = time.monotonic()
    history = []
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    for ep, parts in enumerate(epochs):
        net.train()
        gradients = 0
        running = 0.0
        epochrows = 0
        opt.zero_grad(set_to_none=True)
        tlast = tepoch = time.monotonic()
        for b, ix in enumerate(parts):
            z = flat_logits(net, [data[i] for i in ix])
            gold = torch.tensor([y[i] for i in ix], device="cuda")
            loss = F.cross_entropy(z, gold, reduction="sum")
            (loss / args.update_rows).backward()
            running = running + loss.detach()
            epochrows += len(ix)
            gradients += len(ix)
            seen += len(ix)
            if gradients >= args.update_rows or b == len(parts) - 1:
                for p in active:
                    if p.grad is not None:
                        p.grad.mul_(args.update_rows / gradients)
                step += 1
                fraction = seen / total
                warm = 0.045
                lr = args.lr * min(
                    0.1 + 0.9 * fraction / warm,
                    1.0,
                    0.18
                    + 0.82 * math.cos(max(0, fraction - warm) * math.pi / (2 * (1 - warm))) ** 2,
                )
                for g in opt.param_groups:
                    g["lr"] = lr
                norm = torch.nn.utils.clip_grad_norm_(active, 1.0, error_if_nonfinite=True)
                opt.step()
                opt.zero_grad(set_to_none=True)
                gradients = 0
                if step == 1 or time.monotonic() - tlast > 30 or b == len(parts) - 1:
                    tlast = time.monotonic()
                    print(
                        time.strftime("%H:%M:%S"),
                        "epoch",
                        ep + 1,
                        "mb",
                        b + 1,
                        len(parts),
                        "step",
                        step,
                        "progress %.1f%%" % (100 * fraction),
                        "avg %.4f" % (running.item() / epochrows),
                        f"lr {lr:.2g}",
                        f"norm {norm.item():.2f}",
                        "%.1f rows/s" % (epochrows / (time.monotonic() - tepoch)),
                        f"peak {torch.cuda.max_memory_allocated() / 2**20:.0f} MiB",
                    )
        del z, loss
        torch.cuda.empty_cache()
        m = evaluate()
        value = validation_utility(m)
        elapsed = time.monotonic() - train_t0
        print("DEV", ep + 1, brief(m), f"elapsed {elapsed:.1f}s")
        history.append(
            {
                "epoch": ep + 1,
                "elapsed": elapsed,
                "utility": value,
                "loss": running.item() / epochrows,
                "dev": m,
            }
        )
        dump(history, run / "history.json")
        if value > best:
            best = value
            weights = run / "tuned.safetensors"
            save_file({k: p.detach().cpu().contiguous() for k, p in params.items()}, weights)
            dump(header | history[-1] | {"tuned_sha256": digest(weights)}, run / "training.json")
            print("Saved best", ep + 1)


if __name__ == "__main__":
    train(configure())
