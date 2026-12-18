"""Audit the split boundaries and optionally compare new forward passes to saved scores."""

import argparse
import hashlib
import itertools
import re
from collections import defaultdict

import numpy as np
from evaluate import test_scores, verify_files
from kev.chat import canonical, parse
from kev.common import DATA, STAGES, TRAINING, cutoffs, read_json
from kev.metrics import decisions
from kev.records import SHEETS, input_hash, read_sets


def audit(sheets):
    keys = []
    for name, rows in zip(SHEETS, sheets, strict=True):
        text = set()
        for r in rows:
            if not r.chat:
                continue
            turns = canonical(r.turns)
            if canonical(parse(r.chat)) != turns:
                raise ValueError(f"现场输入解析与原文不一致 {r.uid}。")
            clean = "".join(t.partition("：")[2] for t in turns)
            text.add(re.sub(r"[\W_]+", "", clean).casefold())
        keys.append(
            (
                name,
                {
                    "样本编号": {r.uid for r in rows},
                    "组号": {r.family for r in rows},
                    "全部正文摘要": {r.digest for r in rows},
                    "可读正文去符号": text,
                },
            )
        )
        print(
            name, len(rows), "条，其中可读正文通过回放检查", sum(bool(r.chat) for r in rows), "条。"
        )
    for (left, a), (right, b) in itertools.combinations(keys, 2):
        overlap = {key: len(a[key] & b[key]) for key in a}
        print(f"{left} × {right}", overlap)
        if any(overlap.values()):
            raise ValueError("发现交叉样本。")


def layout(rows):
    """Recover the independent 144-chat chunks used at evaluation time."""
    start = 0
    for part in read_json(DATA / "source/partitions.json"):
        end = start + part["count"]
        if input_hash(rows[start:end]) != part["sha"]:
            raise ValueError("测试分区与存档不一致。")
        order = sorted(range(start, end), key=lambda i: sum(map(len, rows[i].turns)))
        for j in range(0, len(order), 144):
            yield order[j : j + 144]
        start = end
    if start != len(rows):
        raise ValueError("原始分区未覆盖所有样本。")


def repeat_batches(rows, indices, model):
    """Use the original padding, even when spot checking only part of the sample."""
    import torch
    from kev.network import batches, flat_logits

    wanted = set(indices)
    results = {i: np.full((5, 5), np.nan, dtype=np.float32) for i in indices}
    completed = 0
    with torch.inference_mode():
        for chunk in layout(rows):
            if wanted.isdisjoint(chunk):
                continue
            encoded = [item for i in chunk for item in model.fmt(rows[i].turns)]
            order = sorted(range(len(encoded)), key=lambda j: len(encoded[j][0]))
            for block in batches(order, encoded, 2816, 28):
                if all(chunk[j // 5] not in wanted for j in block):
                    continue
                logits = flat_logits(model.net, [encoded[j] for j in block]).cpu()
                for j, z in zip(block, logits, strict=True):
                    i = chunk[j // 5]
                    if i in wanted:
                        results[i][j % 5] = z.numpy()
            completed += len(wanted.intersection(chunk))
            if len(indices) > 500:
                print(f"{model.stage}  {completed}/{len(indices)}", flush=True)
    scores = torch.from_numpy(np.stack([results[i] for i in indices]))
    return (scores / model.temp).softmax(-1).numpy()


def replay_model(rows, per_part, device):
    from kev.predict import Predictor

    model = Predictor(device)
    ref = test_scores(rows, read_json(TRAINING / "final.lock")["winner"]["sha256"])
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[r.use].append(i)
    selected = []
    for members in groups.values():
        chosen = sorted(members, key=lambda i: hashlib.sha256(rows[i].uid.encode()).digest())
        selected.extend(chosen[:per_part] if per_part else members)
    print(f"现场推理 {len(selected)} 条，涵盖 {len(groups)} 种测试用途。")
    ix = sorted(selected)
    for stage in STAGES:
        model.activate(stage)
        real = repeat_batches(rows, ix, model)
        saved = ref[stage][ix]
        cut = cutoffs()[stage]
        a, b = decisions(real, cut), decisions(saved, cut)
        diff = np.abs(real - saved)
        print(stage, "逐项分值完全相同", int(np.sum(np.all(diff == 0, axis=(1, 2)))))
        print(
            stage,
            "等级相同",
            int(np.sum(a.grade == b.grade)),
            "四类风险判断相同",
            int(np.sum(np.all(a.hits == b.hits, axis=1))),
            "最大分差",
            round(float(diff.max()), 6),
        )
        if not np.isfinite(diff).all():
            raise ValueError("存在无效现场分数。")
        for j in np.flatnonzero((a.grade != b.grade) | np.any(a.hits != b.hits, axis=1))[:10]:
            print("差异编号", rows[ix[j]].uid, a.grade[j], b.grade[j])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inference", type=int, default=None, help="每种用途抽取 N 条重新推理，0 表示全部"
    )
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    args = parser.parse_args()
    if args.inference is not None and args.inference < 0:
        parser.error("请指定非负整数。")
    verify_files()
    sheets = read_sets(SHEETS)
    audit(sheets)
    if args.inference is not None:
        if any(not row.chat for row in sheets[-1]):
            parser.error("完整推理复核需要有原文的本地工作簿，见 data/README.md。")
        replay_model(sheets[-1], args.inference, args.device)
