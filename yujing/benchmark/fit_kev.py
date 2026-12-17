"""Adapt original Kev with speaker-aware prompts and masked, task-specific supervision."""

from __future__ import annotations

import argparse
import math
import random
import re
import time

import numpy as np
import torch
import torch.nn.functional as F
from safetensors.torch import save_file

from yujing.benchmark.dataset import HOME, input_hash
from yujing.benchmark.prompts import batch_scores
from yujing.benchmark.quality import MANIFEST, task, training_data
from yujing.benchmark.selection import Selection, summary_line
from yujing.domain.decisions import target
from yujing.domain.policy import CATS
from yujing.files import digest, dump
from yujing.inference.kev import Format, batches, build, flat_logits, trainable


def make_questions(row, fmt, rng, neg):
    branches = fmt(row["turns"])
    if task(row) == "full":
        for i, y in enumerate(target(row)):
            if y or rng.random() < neg:
                yield branches[i], y, 1.0
    else:
        c = CATS.index(row["category"])
        # The binary risk loss has no target for the severity or the other three classes.
        weight = {"tele": 0.8, "swsr": 0.8}.get(row["set"], 1.0)
        yield branches[c], 5 + int(row["truth"]), weight


def question_loss(z, y, temp):
    binary = y >= 5
    coarse = torch.stack(
        [torch.logsumexp(z[:, :2] / temp, 1), torch.logsumexp(z[:, 2:] / temp, 1)], 1
    )
    return torch.where(
        binary,
        F.cross_entropy(coarse, (y - 5).clamp(min=0), reduction="none"),
        F.cross_entropy(z / temp, y.clamp(max=4), reduction="none"),
    )


class Experiment:
    def __init__(self):
        self.tok, self.net, self.temp = build()


def run(args):
    if (HOME / "final.lock").exists():
        raise RuntimeError("本轮已冻结，继续训练需建立新实验并准备未使用的独立测试。")
    from yujing.tools.weights import assets

    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,36}", args.name):
        raise ValueError("实验名无效。")
    if not all(f.matches(check_digest=True) for f in assets()):
        raise ValueError("上游模型校验未通过。")
    root = HOME / args.name
    if root.exists():
        raise ValueError("请为本次实验选择新的文件名。")
    train, dev = training_data()
    train = [r for r in train if r["set"] != "tele"]
    judge = Selection(dev)
    torch.manual_seed(args.seed)
    random.seed(args.seed)
    rng = random.Random(args.seed)
    model = Experiment()
    net = model.net
    fmt = Format(model.tok, args.prompt)
    params = trainable(net)
    for name, p in params.items():
        m = re.search(r"layers\.(\d+)\.", name)
        if m and int(m[1]) < 24 - args.layers:
            p.requires_grad_(False)
    active = [p for p in params.values() if p.requires_grad]
    opt = torch.optim.AdamW(active, lr=args.lr, fused=True, weight_decay=0.01)
    selected = []
    for row in train:
        selected.extend(make_questions(row, fmt, rng, args.neg))
    data = [t[0] for t in selected]
    labels = torch.tensor([t[1] for t in selected], device="cuda", dtype=torch.long)
    weights = torch.tensor([t[2] for t in selected], device="cuda")
    n = sum(p.numel() for p in active)
    root.mkdir(parents=True, exist_ok=False)
    settings = {
        "family": "kev",
        "config": vars(args),
        "rows": len(train),
        "train_input": input_hash(train),
        "manifest": digest(MANIFEST),
        "validation_input": judge.sha,
        "n": n,
        "questions": len(data),
        "torch": str(torch.__version__),
        "device": torch.cuda.get_device_name(0),
        "temperature": model.temp,
    }
    print("开始", settings, flush=True)
    dump(settings, root / "run.json")
    history = []
    best = -1
    start = time.monotonic()
    seen = 0
    torch.cuda.reset_peak_memory_stats()
    for epoch in range(1, args.epochs + 1):
        order = list(range(len(data)))
        rng.shuffle(order)
        groups = []
        for start_i in range(0, len(order), 384):
            window = sorted(order[start_i : start_i + 384], key=lambda j: len(data[j][0]))
            groups.extend(batches(window, data, args.tokens, args.batch))
        rng.shuffle(groups)
        net.train()
        opt.zero_grad(set_to_none=True)
        running = torch.zeros((), device="cuda")
        cur = acc = 0
        for j, ix in enumerate(groups):
            z = flat_logits(net, [data[i] for i in ix])
            loss = (question_loss(z, labels[ix], model.temp) * weights[ix]).sum()
            running.add_(loss.detach())
            (loss / args.update).backward()
            acc += len(ix)
            cur += len(ix)
            if acc >= args.update or j + 1 == len(groups):
                seen += acc
                progress = seen / (args.epochs * len(data))
                scale = min(
                    0.1 + 0.9 * progress / 0.07,
                    0.15 + 0.85 * math.cos(max(0.0, progress - 0.07) * math.pi / (2 * 0.93)) ** 2,
                )
                for group in opt.param_groups:
                    group["lr"] = args.lr * scale
                torch._foreach_mul_(
                    [p.grad for p in active if p.grad is not None], args.update / acc
                )
                torch.nn.utils.clip_grad_norm_(active, 1.0, error_if_nonfinite=True)
                opt.step()
                opt.zero_grad(set_to_none=True)
                acc = 0
            if j in (0, 20) or (j + 1) % 300 == 0:
                print(
                    "epoch",
                    epoch,
                    cur,
                    "/",
                    len(data),
                    "loss",
                    round(running.item() / cur, 5),
                    "sec",
                    round(time.monotonic() - start),
                    "peak MiB",
                    round(torch.cuda.max_memory_allocated() / 2**20),
                    flush=True,
                )
        prob = batch_scores(model, dev, fmt)
        result = judge.select(prob)
        print(summary_line(f"{args.name} {epoch}", result), flush=True)
        np.savez_compressed(root / f"val-{epoch}.npz", p=prob, sha=judge.sha)
        record = {
            "epoch": epoch,
            "loss": running.item() / cur,
            "seconds": round(time.monotonic() - start, 1),
            "peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
            **result,
        }
        history.append(record)
        dump(history, root / "history.json")
        if result["rank"]["score"] > best:
            best = result["rank"]["score"]
            temp = root / "pending.safetensors"
            path = root / "model.safetensors"
            save_file({k: p.detach().cpu().contiguous() for k, p in params.items()}, temp)
            temp.replace(path)
            dump({**settings, **record, "sha256": digest(path)}, root / "selected.json")
    print("finished", args.name, best, flush=True)


def arguments():
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--prompt", choices=["short", "zh", "social"], default="social")
    p.add_argument("--seed", type=int, default=3412)
    p.add_argument("--epochs", type=int, default=2)
    p.add_argument("--layers", type=int, default=10)
    p.add_argument("--lr", type=float, default=4e-5)
    p.add_argument("--neg", type=float, default=0.38)
    p.add_argument("--tokens", type=int, default=720)
    p.add_argument("--batch", type=int, default=9)
    p.add_argument("--update", type=int, default=32)
    args = p.parse_args()
    if (
        not 0 <= args.neg <= 1
        or not 1 <= args.layers <= 24
        or min(args.epochs, args.lr, args.batch, args.tokens, args.update) <= 0
    ):
        p.error("参数不合法。")
    return args


if __name__ == "__main__":
    run(arguments())
