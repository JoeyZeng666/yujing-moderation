"""Verify the frozen run or explicitly train in a separate, new output directory."""

import argparse
import random
from pathlib import Path

from kev.common import (
    RELEASE,
    TRAINING,
    compact,
    fingerprint,
    read_json,
    verify_manifest,
    verify_models,
)
from kev.records import input_hash, read_sets
from kev.validation import replay


def questions(rows, rng, fmt=None):
    """Only use annotated targets. With no tokenizer, return branch IDs for auditing."""
    encoded, labels, weights = [], [], []
    for row in rows:
        truth = row.targets()
        parts = fmt(row.turns) if fmt else [f"{row.uid}.{i}" for i in range(5)]
        if row.category is not None:
            chosen = [row.category]
        else:
            chosen = [i for i, y in truth.items() if y or rng.random() < 0.32]
            if not any(i < 4 for i in chosen):
                chosen.append(rng.randrange(4))
        for i in chosen:
            y = truth[i]
            encoded.append(parts[i])
            labels.append(y)
            weights.append(1.0 if y >= 5 else 0.8 if i == 4 else (1.0, 1.0, 1.1, 1.2, 1.85)[y])
    return encoded, labels, weights


def audit(train, dev):
    pins = read_json(TRAINING / "supervision.json")
    run = read_json(TRAINING / "run.json")
    if input_hash(train) != pins["train_input"] or input_hash(dev) != pins["val_input"]:
        raise ValueError("输入与冻结版本不符。")
    q, y, w = questions(train, random.Random(run["config"]["seed"]))
    if len(q) != pins["count"] or fingerprint(compact([q, y, w])) != pins["sha256"]:
        raise ValueError("训练问题、标签或权重有变化。")
    return run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="仅读取训练集、验证集，复核已完成的实验")
    mode.add_argument("--output", type=Path, help="开始训练，写入尚不存在的新目录")
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.error("输出目录已存在，请另选新目录。")
    train, dev = read_sets(("训练集", "验证集"))
    run = audit(train, dev)
    print(f"训练 {len(train):,} 条 · 问题 {run['questions']:,} 个 · 验证 {len(dev):,} 条")
    if args.check:
        info = verify_manifest()
        points = replay(dev)
        for row in points:
            print(f"{row['epoch']}  阈值 {row['threshold']:.3f}  选模分 {row['kev_score']:.6f}")
        final = read_json(TRAINING / "final.lock")["winner"]
        if any(final[k] != info[k] for k in ("sha256", "threshold", "epoch")):
            raise ValueError("部署文件与实验胜出版本不符。")
        print(f"已核对清单、训练问题、标注与验证分数。选中第 {info['epoch']} 轮。")
        return
    if any(not r.chat for rows in (train, dev) for r in rows):
        parser.error("训练需要本地授权的完整语料，请参考 data/README.md。公开索引不含第三方原文。")
    verify_models(base_only=True)
    from kev.fitting import fit

    fit(
        args.output,
        train,
        dev,
        argparse.Namespace(**run["config"]),
        {
            "train_input": input_hash(train),
            "validation_input": input_hash(dev),
            "adapter": read_json(RELEASE)["adapter"],
            "rows": len(train),
            "dev_rows": len(dev),
        },
        questions,
    )


if __name__ == "__main__":
    main()
