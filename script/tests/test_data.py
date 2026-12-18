import sys
import unittest
from pathlib import Path

from kev.common import REPORT, read_json

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "demo"))
from samples import page


class ReleaseData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = read_json(REPORT)

    def test_last_page_of_each_sheet(self):
        for sheet, n in [("训练集", 9542), ("验证集", 1753), ("测试集", 12379)]:
            data = page({"sheet": sheet, "page": "999999"})
            self.assertEqual(data["total"], n)
            self.assertEqual(len(data["rows"]), n % 10)
            self.assertEqual(data["page"], data["pages"])
            self.assertEqual(data["rows"][0]["models"] is None, sheet == "训练集")

    def test_filters_equal_report(self):
        for mode in ("dev", "fixed"):
            d = self.report["modes"][mode]
            for name, key in [("漏报", "fn"), ("误报", "fp")]:
                data = page({"scope": "真实多轮回复", "result": name, "policy": mode})
                self.assertEqual(data["total"], d["chain"]["after"][key])
                self.assertTrue(all(r["models"]["after"]["result"] == name for r in data["rows"]))
            self.assertEqual(
                page({"scope": "合成分级", "result": "正确", "policy": mode})["total"],
                sum(r[i] for i, r in enumerate(d["graded"]["after"]["matrix"])),
            )

    def test_bounds_and_literal_search(self):
        for arg in (
            {"size": "21"},
            {"page": "0"},
            {"size": "-1"},
            {"policy": "dev OR 1=1"},
            {"sheet": "all"},
        ):
            with self.assertRaises(ValueError):
                page(arg)
        self.assertEqual(page({"query": "' OR 1=1 --"})["total"], 0)
        self.assertEqual(page({"query": "不存在的样本编号-041257", "size": "10"})["rows"], [])
        self.assertLessEqual(len(page({"size": "20"})["rows"]), 20)

    def test_frozen_primary_counts(self):
        d = self.report["modes"]["dev"]
        self.assertEqual([d["chain"][s]["tp"] for s in ("before", "after")], [59, 28])
        self.assertEqual(d["fresh"]["after"]["fn"], 497)
        self.assertEqual(d["graded"]["after"]["matrix"], [[21, 4, 2], [8, 168, 19], [2, 33, 235]])
        self.assertEqual(
            d["graded"]["tencent"]["matrix"], [[1, 0, 26], [24, 9, 162], [11, 10, 249]]
        )
        self.assertEqual(d["pairs"], {"n": 137, "before": 84, "after": 102})
