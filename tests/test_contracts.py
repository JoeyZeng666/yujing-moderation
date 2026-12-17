"""Pure-Python unit tests. Do not consume any model predictions."""

import unittest

from yujing.domain.decisions import unpack
from yujing.domain.text import canonical, parse
from yujing.evaluation.metrics import ranking, summary


def probs(*labels):
    return [[float(j == k) for j in range(2 if i == 4 else 5)] for i, k in enumerate(labels)]


class Tests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse("好呀！"), ["A：好呀！"])
        self.assertEqual(parse("小王：你去吗？\n  苏:去！"), ["小王：你去吗？", "苏：去！"])
        self.assertEqual(parse("https://example.org"), ["A：https://example.org"])
        self.assertEqual(
            parse("A: 你好 B：你也好 A: 周末有空吗？"), ["A：你好", "B：你也好", "A：周末有空吗？"]
        )
        for bad in [
            "A：",
            "A：你好\n到底谁说的",
            "\n",
            None,
            "a" * 361,
            "\n".join(["A：嗨"] * 15),
            "\ud800",
        ]:
            with self.assertRaises(ValueError):
                parse(bad)
        self.assertEqual(
            canonical(parse("小王：a\n小李：b\n小王：c")), canonical(parse("Y：a\nZ：b\nY：c"))
        )

    def test_aggregation(self):
        a = unpack(probs(1, 0, 3, 4, 0))
        self.assertEqual(a["overall_level"], "P0")
        self.assertEqual(a["categories"]["骚扰"]["level"], "P1")
        self.assertEqual(a["categories"]["涉政"]["level"], None)
        self.assertTrue(a["categories"]["涉政"]["related"])
        self.assertEqual(unpack(probs(0, 1, 0, 0, 1))["overall_level"], "UNKNOWN")
        self.assertEqual(unpack(probs(0, 1, 0, 0, 0))["overall_level"], "NONE")
        self.assertEqual(unpack(probs(0, 1, 0, 2, 1))["overall_level"], "P2")
        v = probs(0, 0, 0, 0, 0)
        v[2] = [0.2, 0.25, 0.21, 0.32, 0.02]
        self.assertEqual(unpack(v)["overall_level"], "P1")

    def test_metrics(self):
        y = [
            {
                "family": "same",
                "turns": ["A：来吗"],
                "topics": ["骚扰"],
                "risks": b,
                "uncertain": False,
            }
            for b in [{}, {"骚扰": "P1"}]
        ]
        y += [
            {"family": "no", "turns": ["A：那件事"], "topics": [], "risks": {}, "uncertain": True}
        ]
        p = list(map(unpack, [probs(0, 0, 1, 0, 0), probs(0, 0, 3, 0, 0), probs(0, 0, 0, 0, 1)]))
        m = summary(y, p)
        self.assertEqual(
            (m["risk"]["n"], m["risk"]["f1"], m["pairs"]["acc"], m["grade_acc"]), (2, 1, 1, 1)
        )
        p[0] = p[1]
        m = summary(y, p)
        self.assertEqual(
            (m["risk"]["fp"], m["risk"]["fn"], m["pairs"]["acc"], m["grade_ok"]), (1, 0, 0, 2)
        )

    def test_curve(self):
        def score(z):
            v = probs(0, 0, 0, 0, 0)
            v[1] = [1 - z, 0, 0, z, 0]
            return unpack(v)

        rows = [{"risks": r, "uncertain": False} for r in [{"色情": "P1"}, {}]]
        self.assertEqual(ranking(rows, [score(0.9), score(0.1)])["roc_auc"], 1)
        self.assertEqual(ranking(rows, [score(0.8), score(0.8)])["roc_auc"], 0.5)
        self.assertEqual(ranking(rows, [score(0.1), score(0.8)])["targets"]["95"]["fp"], 1)

    def test_probabilities_and_labels_in_the_archived_replay(self):
        import json
        from contextlib import closing

        from yujing.datasets.schema import SHARE, connect_readonly

        with closing(connect_readonly(SHARE)) as db:
            for (payload,) in db.execute("SELECT payload FROM replay"):
                example = json.loads(payload)
                for stage in ("before", "after"):
                    for result in example[stage]["categories"].values():
                        self.assertGreaterEqual(result["topic_score"], result["risk_score"])
                        self.assertTrue(0 <= result["risk_score"] <= 1)
                        self.assertAlmostEqual(sum(result["outcome_scores"].values()), 1, places=5)
                        if result["level"]:
                            self.assertTrue(result["related"])
