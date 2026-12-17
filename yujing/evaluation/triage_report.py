"""Three-grade comparison for the web page, spreadsheet and standard-library audit."""

from __future__ import annotations

import csv
import io
from collections import Counter
from contextlib import closing
from functools import lru_cache

from yujing.datasets.schema import connect_readonly
from yujing.evaluation.competition import INDEX
from yujing.evaluation.triage import CLOUD, GRADES, LEVELS, SYSTEMS, group, summarize
from yujing.evaluation.triage_data import PILOT_HASH, records
from yujing.paths import OUT

CSV = OUT / "分级对比.csv"
NAMES = {"tencent": "腾讯云", "after": "本机"}
LABELS = {"P0": "P0 拦截候选", "P1": "P1 人工复核", "OTHER": "其余"}
SETS = {"dialogs": "合成分级对话", "pilot": "微博 AI 试标", "variants": "合成变体对照"}
PUBLIC = {
    "primary": "公开主测试",
    "social": "仅微博",
    "direct": "直接攻击回复",
    "fraud": "诈骗短信",
    "tests": "全部测试",
    "dev": "全部验证",
    "special": "专项测试",
}


def public_counts(observed):
    """These sources have no action references. Do not invent any grade-specific scores."""
    buckets = {k: [] for k in ("primary", "social", "direct", "fraud")}
    for part, purpose, label, values in observed:
        if purpose == "primary":
            buckets["primary"].append(values)
            if part != "chifraud":
                buckets["social"].append(values)
        if part == "sccd2" and label == "直接攻击":
            buckets["direct"].append(values)
        if part in ("bank2", "money2", "other2"):
            buckets["fraud"].append(values)
    result = {}
    for name, rows in buckets.items():
        item = {"n": len(rows)}
        for system in SYSTEMS:
            counts = Counter(r[system] for r in rows)
            raw = CLOUD if system == "tencent" else GRADES
            item[system] = {key: counts[key] for key in raw}
        result[name] = item
    # Only aggregate stored decisions. Never count the re-redaction pass a second time.
    with closing(connect_readonly(INDEX)) as db:
        for name, splits in {
            "tests": ("holdout", "special", "test", "real", "variants"),
            "dev": ("nextdev", "dev"),
            "special": ("special",),
        }.items():
            item = {"tencent": dict.fromkeys(CLOUD, 0), "after": dict.fromkeys(GRADES, 0), "n": 0}
            groups = db.execute(
                """SELECT json_extract(payload,'$.tencent.suggestion'),
                          json_extract(payload,'$.after.level'),count(*)
                   FROM results WHERE split IN ("""
                + ",".join("?" * len(splits))
                + ") GROUP BY 1,2",
                splits,
            )
            for cloud, grade, count in groups:
                item["n"] += count
                item["tencent"][cloud] += count
                item["after"][grade] += count
            result[name] = item
    return result


def comparisons(rows):
    return {"full": summarize(rows), "omit": summarize(rows, omit_p2=True)}


@lru_cache(maxsize=1)
def snapshot():
    fixed, observed = records()
    return {
        "version": PILOT_HASH,
        "scopes": {key: comparisons(fixed[key]) for key in SETS},
        "public": public_counts(observed),
    }


def spreadsheet(data):
    """A blank cell is not measurable. Rates are fractions in [0,1]."""
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    header = [
        "参考来源",
        "参考P2",
        "总条数",
        "参考不明",
        "剔除P2",
        "参与对比",
        "系统",
        "级别",
        "应为这级",
        "判为这级",
        "判对",
        "误判成这级",
        "本级漏判",
        "本级判成P0",
        "本级判成P1",
        "本级判成其余",
        "判出的有几成对(精确率)",
        "该找的找对几成(召回率)",
        "其他级误判至此(误报率)",
        "本级错过几成(漏报率)",
        "是否属于这级的判断准确率",
        "三级完全一致率",
    ]
    writer.writerow(header)
    for scope, variants in data["scopes"].items():
        for version, item in variants.items():
            for system, value in item["systems"].items():
                for level, metrics in value["levels"].items():
                    writer.writerow(
                        [
                            SETS[scope],
                            "归入其余" if version == "full" else "剔除",
                            item["total"],
                            item["reference"]["UNKNOWN"],
                            item["omitted"],
                            item["n"],
                            NAMES[system],
                            LABELS[level],
                            metrics["expected"],
                            metrics["predicted"],
                            metrics["correct"],
                            metrics["extra"],
                            metrics["missed"],
                            *[value["matrix"][level][col] for col in LEVELS],
                            *[
                                metrics[k]
                                for k in ("precision", "recall", "fpr", "fnr", "accuracy")
                            ],
                            value["accuracy"],
                        ]
                    )
    for name, item in data["public"].items():
        for system in SYSTEMS:
            for level in LEVELS:
                count = sum(n for k, n in item[system].items() if group(k) == level)
                fields = [
                    PUBLIC[name],
                    "仅计数量",
                    item["n"],
                    "",
                    "",
                    "",
                    NAMES[system],
                    LABELS[level],
                    "",
                    count,
                ]
                writer.writerow([*fields, *([""] * (len(header) - len(fields)))])
    return out.getvalue().encode("utf-8-sig")


def audit():
    data = snapshot()
    if spreadsheet(data) != CSV.read_bytes():
        raise ValueError("分级对比表与已记录的逐条判定不符。")
    for scope, versions in data["scopes"].items():
        result = versions["full"]
        print(
            f"{SETS[scope]}　计分 {result['n']} 条　"
            + "　".join(
                f"{NAMES[k]} 三级判对 {v['correct']} 条" for k, v in result["systems"].items()
            )
        )


if __name__ == "__main__":
    CSV.write_bytes(spreadsheet(snapshot()))
    audit()
