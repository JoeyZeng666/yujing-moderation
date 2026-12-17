"""Prevent false wins from label leakage, denominator changes and cross-task gradients."""

import unittest
from importlib.util import find_spec

HAVE_NP = find_spec("numpy") is not None
HAVE_TORCH = find_spec("torch") is not None and find_spec("transformers") is not None


def dialogue(text, family="demo"):
    return {"turns": ["A：" + x for x in text.split("|")], "family": family}


class QualityTests(unittest.TestCase):
    def test_near_and_repeated_replies(self):
        from yujing.benchmark.quality import Nearby

        seen = Nearby()
        seen.add(dialogue("天气还不错|周六早上八点我们一起去看展吗"))
        self.assertEqual(seen.match(dialogue("下雨|周六早上八点我们一起去看展吗")), "same_reply")
        self.assertEqual(
            seen.match(dialogue("天气还不错！|周六早上八点我们一起去看展吗？")), "exact"
        )
        self.assertEqual(seen.match(dialogue("天气还不错|周六早上七点我们一起去看展吗")), "near")
        self.assertIsNone(seen.match(dialogue("明天我得请假。")))

    def test_uniform_web_has_no_explicit_marker(self):
        from yujing.benchmark.webcheck import sanitize_web

        self.assertEqual(sanitize_web("附近【测试：123456】已开业[已隐藏]"), "附近 已开业")


@unittest.skipUnless(HAVE_NP, "requires numpy")
class MetricTests(unittest.TestCase):
    def test_review_counts_and_topic_unknowns(self):
        from yujing.benchmark.metrics import compare, gold

        rows = [
            {
                "set": "extra",
                "split": "holdout",
                "family": str(i),
                "truth": y,
                "before": {"level": "NONE"},
                "after": {"level": lev},
                "low_fp": False,
                "tencent": {"suggestion": cloud},
            }
            for i, (y, lev, cloud) in enumerate(
                [(True, "P1", "Review"), (True, "P2", "Pass"), (False, "UNKNOWN", "Block")]
            )
        ]
        self.assertIsNone(gold({**rows[0], "set": "public2"}))
        self.assertIsNone(gold({**rows[0], "split": "special"}))
        stats = compare(rows, interval=True)
        self.assertEqual(stats["tencent"]["tp"], 1)
        self.assertEqual(stats["block"]["tp"], 0)
        self.assertEqual(stats["tencent"]["fp"], 1)
        self.assertEqual(stats["unknown"], 1)
        self.assertEqual(stats["paired"]["local_only"], 2)
        self.assertAlmostEqual(stats["paired"]["delta"], 2 / 3)
        with self.assertRaises(ValueError):
            compare(rows[:2])

    def test_thresholds_on_dev_only(self):
        from yujing.benchmark.selection import Selection

        with self.assertRaises(ValueError):
            Selection([{"split": "holdout"}])

    def test_cut_preserves_severity(self):
        import numpy as np

        from yujing.benchmark.selection import adjust, outputs

        p = np.random.default_rng(51).dirichlet(np.ones(5), size=(120, 5))
        for t in (0.21, 0.58, 0.77):
            calibrated = adjust(p, t)
            self.assertTrue(np.allclose(calibrated.sum(2), 1))
            for x, y in zip(outputs(p, t), outputs(calibrated)):
                self.assertTrue(np.array_equal(x, y))


@unittest.skipUnless(HAVE_NP and HAVE_TORCH, "requires inference dependencies")
class MaskTests(unittest.TestCase):
    def test_context_pair_gradient_only_changes_the_contrasted_risk(self):
        import random

        import torch

        from yujing.benchmark.pairs import Paired

        data = [
            {**dialogue(a + "|下班后去接你"), "set": "train", "risks": r, "uncertain": u}
            for a, r, u in [
                ("别再找我", {"骚扰": "P1"}, False),
                ("请来一趟", {}, False),
                ("现在吗", {}, True),
            ]
        ]
        pairs = Paired(data, [([1] * 5, 0)] * 3)
        self.assertEqual(pairs.paired, 1)
        order = pairs.batches(random.Random(31), 16, 2)
        self.assertEqual(sorted(map(sorted, order)), [[0, 1], [2]])
        x = torch.zeros(3, 21, requires_grad=True)
        pairs.loss(x, [0, 1, 2]).backward()
        self.assertEqual(torch.nonzero(x.grad).tolist(), [[0, 2], [1, 2]])
        self.assertLess(x.grad[0, 2], 0)
        self.assertGreater(x.grad[1, 2], 0)

    def test_partial_task_gradients(self):
        import torch

        from yujing.benchmark.fit_encoder import labels, loss_by_row
        from yujing.inference.encoder import decode

        raw = torch.zeros((3, 21), requires_grad=True)
        public = [
            {"set": source, "category": cat, "truth": y}
            for source, cat, y in [
                ("cold_train", "骚扰", True),
                ("tele", "诈骗", False),
                ("swsr", "骚扰", False),
            ]
        ]
        loss_by_row(raw, torch.tensor([labels(r) for r in public])).mean().backward()
        self.assertEqual(torch.nonzero(raw.grad).tolist(), [[0, 2], [1, 3], [2, 2]])
        self.assertTrue(torch.allclose(decode(raw).sum(-1), torch.ones(3, 5)))
