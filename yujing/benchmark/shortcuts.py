"""Deliberately restricted controls to quantify style and template shortcuts."""

import re

import numpy as np

from yujing.benchmark.dataset import HOME
from yujing.benchmark.quality import training_data
from yujing.benchmark.selection import binary
from yujing.files import dump


def shape(r):
    turns = r["turns"]
    names = [t[0] for t in turns]
    lens = [len(t) - 2 for t in turns]
    text = "".join(turns)
    return [
        len(turns),
        sum(lens),
        np.std(lens),
        max(lens),
        min(lens),
        lens[0],
        lens[-1],
        sum(a == b for a, b in zip(names, names[1:])),
        int(names[0] == names[-1]),
        len(set(names)),
        len(re.findall(r"\d", text)),
        len(re.findall(r"[a-zA-Z]", text)) - len(turns),
        *[text.count(c) for c in "！。？，、…[]"],
    ]


def lexical(r):
    text = "".join(r["turns"])
    return [
        *shape(r),
        *[
            text.count(c)
            for c in (
                "喂",
                "我",
                "哦",
                "嗯",
                "哈",
                "好",
                "再见",
                "是",
                "请",
                "你",
                "您",
                "谢谢",
                "啊",
            )
        ],
    ]


def control(xs, ds, feature):
    x = np.array([feature(r) for r in xs], float)
    d = np.array([feature(r) for r in ds], float)
    std = x.std(axis=0)
    mean = x.mean(axis=0)

    def emb(y):
        a = np.clip((y - mean) / np.maximum(std, 0.1), -5, 5)
        return np.column_stack([np.ones(len(a)), a, a * a])

    xt, xd = emb(x), emb(d)
    beta = np.zeros(xt.shape[1])
    y = np.array([r["truth"] for r in xs])
    eye = np.eye(len(beta)) * 3
    for _ in range(25):
        p = 1 / (1 + np.exp(-np.clip(xt @ beta, -22, 22)))
        gradient = xt.T @ (p - y) + eye @ beta
        h = (xt.T * (p * (1 - p))) @ xt + eye
        beta -= np.linalg.solve(h, gradient)
        if abs(gradient).max() < 1e-6:
            break
    return binary([r["truth"] for r in ds], xd @ beta >= 0)


def main():
    train, dev = training_data()
    stats = {}
    for part, name in [("cold_train", "cold_dev"), ("tele", "tele"), ("swsr", "swsr")]:
        xs = [r for r in train if r["set"] == part]
        ds = [r for r in dev if r["set"] == name]
        stats[name] = {}
        for fn in (shape, lexical):
            report = control(xs, ds, fn)
            stats[name][fn.__name__] = report
            print(name, fn.__name__, report["accuracy"], report["fp"], report["fn"])
    dump(stats, HOME / "shortcuts.json")


if __name__ == "__main__":
    main()
