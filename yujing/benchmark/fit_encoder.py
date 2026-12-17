"""Supervised training from frozen membership. No cloud or test access."""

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
from yujing.benchmark.encoder_files import BASE, HASHES
from yujing.benchmark.pairs import Paired
from yujing.benchmark.quality import MANIFEST, task, training_data
from yujing.benchmark.selection import Selection, summary_line
from yujing.domain.decisions import target
from yujing.domain.policy import CATS
from yujing.files import digest, dump
from yujing.inference.encoder import INSTRUCTIONS, EncoderInput, SocialEncoder, collate, decode


def labels(row):
    mode = task(row)
    if mode == "full":
        return target(row)
    if row.get("category") not in CATS or type(row.get("truth")) is not bool:
        raise ValueError("单项监督缺少类型或真值。")
    # -1 unknown, -2 only known negative, -3 only known positive.
    values = [-1] * 5
    values[CATS.index(row["category"])] = -3 if row["truth"] else -2
    return values


def components(y):
    classes = y[:, :4]
    positive = (classes >= 2) | (classes == -3)
    return (
        classes,
        positive,
        (classes != -1),
        ((classes >= 0) & (classes < 2)),
        classes >= 2,
        y[:, 4] >= 0,
    )


def loss_by_row(raw, y, smooth=0.0):
    """Unknown tasks get exactly zero gradient, including topics and severity."""
    classes, positive, risk_ok, topic_ok, grade_ok, u_ok = components(y)
    risk_targets = positive.float() * (1 - smooth) + smooth / 2
    risk = F.binary_cross_entropy_with_logits(raw[:, :4], risk_targets, reduction="none")
    topic = F.binary_cross_entropy_with_logits(
        raw[:, 4:8], (classes == 1).float(), reduction="none"
    )
    severity = F.cross_entropy(
        raw[:, 8:20].reshape(-1, 3), (classes - 2).clamp(min=0).flatten(), reduction="none"
    ).reshape(-1, 4)
    unclear = F.binary_cross_entropy_with_logits(
        raw[:, 20], (y[:, 4] == 1).float(), reduction="none"
    )
    # Each full chat supplies four risk decisions. Avoid drowning the rarer one-task examples.
    return (
        (risk * risk_ok).sum(1) / risk_ok.sum(1).clamp(min=1).float().sqrt()
        + 0.19 * (topic * topic_ok).sum(1)
        + 0.55 * (severity * grade_ok).sum(1)
        + 0.32 * unclear * u_ok
    )


def build():
    if digest(BASE / "pytorch_model.bin") != HASHES["pytorch_model.bin"]:
        raise ValueError("中文底座指纹不符。")
    encoder = SocialEncoder(BASE)
    upstream = torch.load(BASE / "pytorch_model.bin", map_location="cpu", weights_only=True)
    old = {
        k[5:]: v
        for k, v in upstream.items()
        if k.startswith("bert.")
        and not k.startswith("bert.pooler.")
        and k != "bert.embeddings.position_ids"
    }
    encoder.bert.load_state_dict(old, strict=True)
    return encoder


def blocks(data, order, budget, max_rows):
    current = []
    longest = 0
    for i in order:
        n = (len(data[i][0]) + 7) // 8 * 8
        if current and (max(n, longest) * (1 + len(current)) > budget or len(current) >= max_rows):
            yield current
            longest = 0
            current = []
        current.append(i)
        longest = max(n, longest)
    if current:
        yield current


def epochs(data, count, rng, budget, rows):
    for _ in range(count):
        order = list(range(len(data)))
        rng.shuffle(order)
        groups = []
        for j in range(0, len(order), 640):
            window = sorted(order[j : j + 640], key=lambda i: len(data[i][0]))
            groups.extend(blocks(data, window, budget, rows))
        rng.shuffle(groups)
        yield groups


@torch.inference_mode()
def evaluate(model, x, device="cuda", budget=4096, precision=True):
    model.eval()
    result = torch.empty((len(x), 21), device=device)
    idx = sorted(range(len(x)), key=lambda i: len(x[i][0]))
    with torch.autocast(device, torch.bfloat16, enabled=(precision and device == "cuda")):
        for ids in blocks(x, idx, budget, 64):
            result[ids] = model(*collate([x[i] for i in ids], device))
    if not torch.isfinite(result).all():
        raise RuntimeError("无效预测。")
    return result.cpu()


def setup_optimizer(net, args):
    params = {}
    for name, p in net.named_parameters():
        backbone = name.startswith("bert.")
        if backbone and args.freeze:
            match = re.search(r"encoder.layer.(\d+)\.", name)
            if not match or int(match[1]) < args.freeze:
                p.requires_grad_(False)
                continue
        rate = args.lr if backbone else args.head_lr
        decay = args.wd if p.ndim > 1 else 0
        params.setdefault((rate, decay), []).append(p)
    return torch.optim.AdamW(
        [
            {"params": pg, "base_lr": lr, "lr": lr, "weight_decay": decay}
            for (lr, decay), pg in params.items()
        ],
        fused=True,
    )


def fit(args):
    if (HOME / "final.lock").exists():
        raise RuntimeError("本轮已冻结，继续训练需建立新实验并准备未使用的独立测试。")
    if not torch.cuda.is_available():
        raise RuntimeError("本次训练需要 CUDA。")
    folder = HOME / args.name
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,37}", args.name):
        raise ValueError("实验名无效。")
    if folder.exists():
        raise ValueError("实验名已存在，请使用新名称。")
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.set_num_threads(4)
    torch.set_float32_matmul_precision("high")
    data, dev = training_data()
    if args.exclude:
        data = [x for x in data if x["set"] not in args.exclude]
    judge = Selection(dev)
    tok = EncoderInput(BASE, args.prompt)
    x = [tok(r["turns"]) for r in data]
    x_dev = [tok(r["turns"]) for r in dev]
    print(
        "训练及验证",
        len(data),
        len(dev),
        "最大分词长度",
        max(len(u[0]) for u in x + x_dev),
        flush=True,
    )
    y = torch.tensor([labels(r) for r in data], device="cuda")
    source_weights = {"swsr": args.swsr, "tele": args.tele, "cold": 0.8}
    weights = torch.tensor([source_weights.get(r["set"], 1.0) for r in data], device="cuda")
    model = build().cuda()
    opt = setup_optimizer(model, args)
    folder.mkdir(parents=True, exist_ok=False)
    n = sum(p.numel() for p in model.parameters())
    print(
        "模型",
        n,
        "可训练",
        sum(p.numel() for p in model.parameters() if p.requires_grad),
        flush=True,
    )
    history = []
    settings = {
        "family": "macbert",
        "config": vars(args),
        "rows": len(data),
        "train_input": input_hash(data),
        "manifest": digest(MANIFEST),
        "validation_input": judge.sha,
        "n": n,
        "torch": str(torch.__version__),
        "device": torch.cuda.get_device_name(0),
    }
    dump(settings, folder / "run.json")
    steps = 0
    best = -1.0
    start = time.monotonic()
    seen = 0
    total = len(data) * args.epochs
    torch.cuda.reset_peak_memory_stats()
    rng = random.Random(args.seed)
    pairs = Paired(data, x) if args.contrast else None
    if pairs is not None:
        print("对照组", pairs.paired, "关系", sum(len(a) for a in pairs.edges.values()), flush=True)
        plan = (pairs.batches(rng, args.budget, args.batch) for _ in range(args.epochs))
    else:
        plan = epochs(x, args.epochs, rng, args.budget, args.batch)
    for epoch, groups in enumerate(plan, 1):
        model.train()
        opt.zero_grad(set_to_none=True)
        loss_total = torch.zeros((), device="cuda")
        accumulated = 0
        cur = 0
        for j, ids in enumerate(groups):
            with torch.autocast("cuda", torch.bfloat16):
                raw = model(*collate([x[i] for i in ids], "cuda"))
            objective = (loss_by_row(raw, y[ids], args.smooth) * weights[ids]).sum()
            if pairs is not None:
                objective = objective + args.contrast * pairs.loss(raw, ids)
            (objective / args.update).backward()
            loss_total.add_(objective.detach())
            accumulated += len(ids)
            cur += len(ids)
            if accumulated >= args.update or j + 1 == len(groups):
                seen += accumulated
                fraction = seen / total
                scale = min(
                    0.06 + 0.94 * fraction / 0.08,
                    0.1 + 0.90 * math.cos(max(fraction - 0.08, 0) * math.pi / (2 * 0.92)) ** 2,
                )
                for group in opt.param_groups:
                    group["lr"] = group["base_lr"] * scale
                if accumulated != args.update:
                    factor = args.update / accumulated
                    torch._foreach_mul_(
                        [p.grad for p in model.parameters() if p.grad is not None], factor
                    )
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
                opt.step()
                opt.zero_grad(set_to_none=True)
                accumulated = 0
                steps += 1
            if j in (0, 15) or (j + 1) % 160 == 0:
                print(
                    f"epoch {epoch} {cur}/{len(data)} · loss {loss_total.item() / cur:.4f} · "
                    f"{time.monotonic() - start:.1f}s · peak {torch.cuda.max_memory_allocated() / 2**20:.0f} MiB",
                    flush=True,
                )
        val = evaluate(model, x_dev, budget=args.budget * 2)
        prob = decode(val).numpy()
        result = judge.select(prob)
        print(summary_line(f"{args.name} {epoch}", result), flush=True)
        record = {
            "epoch": epoch,
            "loss": loss_total.item() / cur,
            "steps": steps,
            "seconds": round(time.monotonic() - start, 2),
            "peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
            **result,
        }
        history.append(record)
        dump(history, folder / "history.json")
        np.savez_compressed(folder / f"val-{epoch}.npz", p=prob, raw=val.numpy(), sha=judge.sha)
        if result["rank"]["score"] > best:
            best = result["rank"]["score"]
            # Save CPU FP32 without the optimizer. A half-written checkpoint can never become live.
            path = folder / "model.safetensors"
            temp = folder / "pending.safetensors"
            save_file(
                {k: v.detach().cpu().contiguous() for k, v in model.state_dict().items()}, temp
            )
            temp.replace(path)
            dump({**settings, **record, "sha256": digest(path)}, folder / "selected.json")
    print(
        "finished", args.name, "best", best, "elapsed", round(time.monotonic() - start), flush=True
    )


def arguments():
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--prompt", choices=INSTRUCTIONS, default="plain")
    p.add_argument("--seed", type=int, default=3412)
    p.add_argument("--lr", type=float, default=2.0e-5)
    p.add_argument("--head-lr", type=float, default=3e-4)
    p.add_argument("--wd", type=float, default=0.01)
    p.add_argument("--epochs", type=int, default=4)
    p.add_argument("--freeze", type=int, default=0)
    p.add_argument("--update", type=int, default=32)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--budget", type=int, default=1664)
    p.add_argument("--tele", type=float, default=0.85)
    p.add_argument("--swsr", type=float, default=0.9)
    p.add_argument("--exclude", nargs="+", default=["tele"])
    p.add_argument("--contrast", type=float, default=0)
    p.add_argument("--smooth", type=float, default=0)
    args = p.parse_args()
    if not 0 <= args.smooth < 1 or not 0 <= args.contrast <= 3:
        p.error("平滑或对照损失系数不合法。")
    if min(args.lr, args.head_lr, args.batch, args.epochs, args.budget, args.update) <= 0:
        p.error("参数必须是正数。")
    return args


if __name__ == "__main__":
    fit(arguments())
