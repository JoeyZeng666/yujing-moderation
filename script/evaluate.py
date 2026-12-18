"""Rebuild the report, per-example CSV and read-only web index from sealed predictions."""

import csv

import numpy as np
from kev.assessment import CLOUD, report
from kev.catalog import index
from kev.common import (
    DATA,
    REPORT,
    RESULTS,
    STAGES,
    TRAINING,
    cutoffs,
    read_json,
    sha256,
    verify_manifest,
    write_json,
)
from kev.metrics import check_scores, decisions
from kev.records import SHEETS, input_hash, read_sets
from kev.validation import replay, saved_scores


def verify_files():
    pins = read_json(DATA / "source/evidence.json")
    for name, digest in pins.items():
        if sha256(DATA / name) != digest:
            raise ValueError(f"原始证据文件变动 {name}。")
    final = read_json(TRAINING / "final.lock")
    winner = final["winner"]
    if (
        sha256(TRAINING / f"val-{winner['epoch']}.npz") != winner["val_sha"]
        or winner["sha256"] != verify_manifest()["sha256"]
    ):
        raise ValueError("权重、验证分值与冻结清单不一致。")
    return winner


def receipts(rows):
    by_id = {row.uid: row for row in rows}
    verified = {}
    with (RESULTS / "cloud.csv").open(encoding="utf-8-sig", newline="") as stream:
        for item in csv.DictReader(stream):
            uid = item["id"]
            if (
                uid in verified
                or item["text_sha256"] != by_id[uid].digest
                or item["suggestion"] not in CLOUD
            ):
                raise ValueError(f"历史腾讯结果未对齐 {uid}。")
            verified[uid] = item
    return verified


def test_scores(rows, model):
    with np.load(RESULTS / "scores.npz", allow_pickle=False) as file:
        if (
            str(file["sha"]) != input_hash(rows)
            or str(file["model"]) != model
            or file["ids"].tolist() != [r.uid for r in rows]
        ):
            raise ValueError("测试样本或模型版本与冻结分值不一致。")
        raw = {s: file[s] for s in STAGES}
    for x in raw.values():
        check_scores(x, len(rows))
    return raw


def decode(scores):
    return {
        mode: {stage: decisions(values, cutoffs(mode)[stage]) for stage, values in scores.items()}
        for mode in ("dev", "fixed")
    }


def curve_csv(points):
    path = TRAINING / "训练曲线.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            ["轮次", "训练损失", "累计秒数", "验证阈值", "选模分", "选模集分级宏平均F1"]
        )
        for p in points:
            writer.writerow(
                [
                    p["epoch"],
                    p["loss"],
                    p["seconds"],
                    p["threshold"],
                    p["kev_score"],
                    p["rank_grades"]["macro_f1"],
                ]
            )


def main():
    winner = verify_files()
    train, dev, test = read_sets(SHEETS)
    points = replay(dev)
    cloud = receipts(dev + test)
    preds = decode(test_scores(test, winner["sha256"]))
    valid = decode(
        {
            stage: saved_scores(name, input_hash(dev))
            for stage, name in zip(STAGES, ("original", winner["epoch"]), strict=True)
        }
    )
    metrics = {
        key: {"cuts": cutoffs(key), **report(test, out, cloud)} for key, out in preds.items()
    }
    sheets = index(
        dict(zip(SHEETS, (train, dev, test), strict=True)),
        {"验证集": valid, "测试集": preds},
        cloud,
    )
    curve_csv(points)
    write_json(
        REPORT,
        {
            "model": "Kev 0.8B",
            "epoch": winner["epoch"],
            "model_sha": winner["sha256"],
            "points": points,
            "sheets": sheets,
            "receipts": len(cloud),
            "modes": metrics,
        },
    )
    print(f"已重新计算 {len(test):,} 条测试与诊断记录，核验了 {len(cloud):,} 条历史云端结果。")
    for key in ("dev", "fixed"):
        for group in ("chain", "fresh", "graded"):
            v = metrics[key][group]
            print(
                f"{key}  {group:<10}  {v['n']:>5}  {v['before']['accuracy']:.2%} → {v['after']['accuracy']:.2%}"
            )


if __name__ == "__main__":
    main()
