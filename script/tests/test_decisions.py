import random
import unittest

import numpy as np
from kev.assessment import ranking, uncertainty
from kev.chat import canonical, parse
from kev.metrics import bands, binary, check_scores, decisions
from kev.records import Sample
from train import questions


def sample(uid, truth, labels):
    return Sample.from_cells(
        [uid, "A：测试", "项目合成", "监督训练", truth, *labels, "否", uid, "train", None]
    )


class Decisions(unittest.TestCase):
    def test_role_mapping_preserves_quotes(self):
        self.assertEqual(canonical(parse("小花：a\n用户2: b\n小花：c")), ["A：a", "B：b", "A：c"])
        self.assertEqual(parse("甲：她说 我:好的"), ["甲：她说 我:好的"])
        self.assertEqual(parse("https://example.org"), ["A：https://example.org"])
        for text in ["", "甲：", "甲：好\n好", "x" * 361, "\n".join(["a：b"] * 15)]:
            with self.subTest(text=text[:3]), self.assertRaises(ValueError):
                parse(text)

    def test_level_is_conditioned_on_a_positive(self):
        p = np.zeros((4, 5, 5))
        p[:, :, 0] = 1
        p[0, 0] = [0.5, 0, 0.3, 0.1, 0.1]
        p[1, 4] = [0.1, 0.9, 0, 0, 0]
        p[2, 0] = [0.1, 0, 0, 0.9, 0]
        p[2, 1] = [0.1, 0, 0, 0, 0.9]
        check_scores(p, 4)
        self.assertEqual(decisions(p, 0.5).grade.tolist(), ["P2", "UNKNOWN", "P0", "NONE"])
        self.assertEqual(decisions(p, 0.51).grade[0], "NONE")
        p[0, 0, 0] = np.nan
        with self.assertRaises(ValueError):
            check_scores(p, 4)

    def test_partial_annotation_only_generates_one_question(self):
        row = sample("u", "单项风险", [None, None, "风险", None])
        self.assertEqual(questions([row], random.Random(1)), (["u.2"], [6], [1.0]))
        with self.assertRaises(ValueError):
            sample("bad", "P0", ["无关"] * 4)

    def test_grade_matrix_and_positive_only(self):
        g = bands(["P0", "P1", "P2", "NONE"], ["P1", "P1", "UNKNOWN", "NONE"])
        self.assertEqual(g["matrix"], [[0, 1, 0], [0, 1, 0], [0, 0, 2]])
        self.assertIsNone(binary([1, 1], [0, 1])["balanced"])
        with self.assertRaises(ValueError):
            bands(["UNKNOWN"], ["NONE"])

    def test_metrics_preserve_tied_scores(self):
        self.assertEqual(ranking([0, 1], np.array([0.4, 0.4])), {"ap": 0.5, "auc": 0.5})
        rows = [sample(k, "无风险", ["无关"] * 4) for k in ("a", "b", "c", "d")]
        y = np.array([0, 1, 0, 1])
        ci = uncertainty(rows, y, y, 1 - y, draws=202)
        self.assertEqual(ci["introduced"], 4)
        self.assertEqual(ci["accuracy95"], [-1.0, -1.0])
