"""CUDA training using question-level sampling and mixed supervision."""

import math
import random
import re
import time

import numpy as np
import torch
from safetensors.torch import save_file
from torch.nn import functional as F

from .common import sha256, write_json
from .network import Format, batches, build, flat_logits, probabilities, trainable
from .validation import Selection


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


def plan(size, encoded, tokens, batch, rng):
    order = list(range(size))
    rng.shuffle(order)
    groups = []
    for i in range(0, size, 512):
        window = sorted(order[i : i + 512], key=lambda j: len(encoded[j][0]))
        groups.extend(batches(window, encoded, tokens, batch))
    rng.shuffle(groups)
    return groups


def rate(progress):
    ramp = 0.07
    if progress <= ramp:
        return 0.1 + 0.9 * progress / ramp
    return 0.12 + 0.88 * math.cos((progress - ramp) / (1 - ramp) * math.pi / 2) ** 2


def fit(out, train, dev, config, meta, make_questions):
    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise RuntimeError("复现实验需要支持 BF16 的 CUDA 显卡。")
    judge = Selection(dev)
    out.mkdir(parents=True, exist_ok=False)
    args = config
    rng = random.Random(args.seed)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    tok, net, temp = build()
    fmt = Format(tok)
    # Save all adapter tensors, including the unchanged lower layers needed for loading.
    params = trainable(net)
    for name, parameter in params.items():
        layer = re.search(r"layers\.(\d+)\.", name)
        if layer and int(layer[1]) < 24 - args.layers:
            parameter.requires_grad_(False)
    active = [p for p in params.values() if p.requires_grad]
    optimizer = torch.optim.AdamW(active, lr=args.lr, fused=True, weight_decay=0.01)
    encoded, labels, scales = make_questions(train, rng, fmt)
    size = len(labels)
    y = torch.tensor(labels, device="cuda", dtype=torch.long)
    weights = torch.tensor(scales, device="cuda")
    meta.update(
        questions=size,
        trainable=sum(p.numel() for p in active),
        temperature=temp,
        torch=str(torch.__version__),
        config=vars(config),
    )
    write_json(out / "run.json", meta)
    best, history, start = -1, [], time.monotonic()
    torch.cuda.reset_peak_memory_stats()
    for epoch in range(1, args.epochs + 1):
        groups = plan(size, encoded, args.tokens, args.batch, rng)
        net.train()
        optimizer.zero_grad(set_to_none=True)
        running = torch.zeros((), device="cuda")
        cur = pending = 0
        for j, ix in enumerate(groups, 1):
            z = flat_logits(net, [encoded[i] for i in ix])
            loss = (question_loss(z, y[ix], temp) * weights[ix]).sum()
            running.add_(loss.detach())
            (loss / args.update).backward()
            pending += len(ix)
            cur += len(ix)
            if pending >= args.update or j == len(groups):
                progress = ((epoch - 1) + cur / size) / args.epochs
                optimizer.param_groups[0]["lr"] = args.lr * rate(progress)
                torch._foreach_mul_(
                    [p.grad for p in active if p.grad is not None], args.update / pending
                )
                torch.nn.utils.clip_grad_norm_(active, 1.0, error_if_nonfinite=True)
                optimizer.step()
                optimizer.zero_grad(set_to_none=True)
                pending = 0
            if j in (1, 20) or j % 100 == 0 or cur == size:
                print(
                    f"epoch {epoch} {cur}/{size} loss {running.item() / cur:.5f} "
                    f"elapsed {time.monotonic() - start:.1f}s "
                    f"peak {torch.cuda.max_memory_allocated() / 2**20:.0f} MiB",
                    flush=True,
                )
        if cur != size:
            raise ValueError("训练批次不完整。")
        net.eval()
        torch.cuda.empty_cache()
        prob = probabilities(net, fmt, temp, dev)
        result = judge.select(prob)
        np.savez_compressed(out / f"val-{epoch}.npz", p=prob, sha=judge.sha)
        record = {
            "epoch": epoch,
            "loss": running.item() / cur,
            "seconds": round(time.monotonic() - start, 1),
            "peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
            **result,
        }
        if result["kev_score"] > best:
            best = result["kev_score"]
            candidate = out / "kev-chat.safetensors"
            pending_path = candidate.with_suffix(".tmp")
            save_file({k: p.detach().cpu().contiguous() for k, p in params.items()}, pending_path)
            pending_path.replace(candidate)
            record["sha256"] = sha256(candidate)
            write_json(out / "selected.json", {**meta, **record})
        history.append(record)
        write_json(out / "history.json", history)
        print(
            "validation",
            epoch,
            "score",
            round(result["kev_score"], 5),
            "cut",
            result["threshold"],
            flush=True,
        )
    print("finished", out.name, best, flush=True)
