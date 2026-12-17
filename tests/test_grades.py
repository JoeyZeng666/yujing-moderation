"""Grade-level audit, including every drill-down, zero denominators and blind review."""

from __future__ import annotations

import csv
import json
import unittest
from collections import Counter
from contextlib import closing
from urllib.parse import urlencode

from yujing.datasets.schema import LOCAL, SHARE, connect_readonly
from yujing.evaluation.pilot import QUOTAS, select_ids
from yujing.evaluation.triage import LEVELS, SYSTEMS, Case, summarize
from yujing.evaluation.triage_data import for_scope
from yujing.evaluation.triage_report import CSV, snapshot, spreadsheet
from yujing.web.grades import query


def case(gold, grade, cloud):
    return Case("fixture", gold, {"after": grade, "tencent": cloud})


class ThreeGrades(unittest.TestCase):
    def test_misgrading_counts_once_overall_and_for_both_affected_levels(self):
        d = summarize([case("P0", "P1", "Block"), case("NONE", "NONE", "Pass")])
        local = d["systems"]["after"]
        self.assertEqual(local["correct"], 1)
        self.assertEqual(local["accuracy"], 0.5)
        self.assertEqual(local["levels"]["P0"]["missed"], 1)
        self.assertEqual(local["levels"]["P1"]["extra"], 1)
        self.assertIsNone(local["levels"]["P0"]["precision"])
        self.assertIsNone(local["levels"]["P1"]["recall"])
        self.assertEqual(local["levels"]["P1"]["fpr"], 0.5)
        self.assertEqual(d["systems"]["tencent"]["correct"], 2)

    def test_never_exclude_a_missed_positive_by_its_prediction(self):
        rows = [
            case("UNKNOWN", "P0", "Review"),
            case("P0", "P2", "Pass"),
            case("P1", "UNKNOWN", "Pass"),
            case("P2", "P1", "Review"),
            case("NONE", "P0", "Block"),
        ]
        full = summarize(rows)
        omit = summarize(rows, True)
        self.assertEqual((full["n"], omit["n"], omit["omitted"]), (4, 3, 1))
        for d in (full, omit):
            after = d["systems"]["after"]
            self.assertEqual(after["levels"]["P0"]["missed"], 1)
            self.assertEqual(after["levels"]["P1"]["missed"], 1)
            self.assertEqual(after["levels"]["OTHER"]["extra"], 2)
            self.assertEqual(after["unfiltered"]["P0"], 2)
            self.assertEqual(after["raw"]["P0"], 1)
        self.assertEqual(full["systems"]["after"]["levels"]["P1"]["extra"], 1)
        self.assertEqual(omit["systems"]["after"]["levels"]["P1"]["extra"], 0)

    def test_empty_and_one_class(self):
        for rows in ([], [case("UNKNOWN", "P0", "Pass")]):
            d = summarize(rows)["systems"]["after"]
            self.assertIsNone(d["accuracy"])
            for metric in ("fpr", "fnr", "precision", "recall", "accuracy"):
                self.assertIsNone(d["levels"]["OTHER"][metric])
        d = summarize([case("P0", "NONE", "Pass")])
        p = d["systems"]["after"]["levels"]["P0"]
        self.assertEqual(p["fnr"], 1)
        self.assertIsNone(p["fpr"])

    def test_published_reference_and_action_totals(self):
        data = snapshot()
        expected = {
            "dialogs": (
                492,
                [[1, 0, 26], [24, 9, 162], [11, 10, 249]],
                [[23, 2, 2], [12, 160, 23], [4, 37, 229]],
            ),
            "pilot": (
                295,
                [[0, 0, 0], [8, 14, 28], [17, 15, 213]],
                [[0, 0, 0], [4, 29, 17], [6, 53, 186]],
            ),
            "variants": (
                400,
                [[0, 4, 24], [13, 16, 137], [9, 7, 190]],
                [[28, 0, 0], [2, 153, 11], [0, 16, 190]],
            ),
        }
        for scope, (n, cloud, local) in expected.items():
            summary = data["scopes"][scope]["full"]
            self.assertEqual(summary["n"], n)
            for system, matrix in (("tencent", cloud), ("after", local)):
                d = summary["systems"][system]
                self.assertEqual([[d["matrix"][r][c] for c in LEVELS] for r in LEVELS], matrix)
                count = sum(matrix[i][i] for i in range(3))
                self.assertEqual(count, d["correct"])
                self.assertEqual(count / n, d["accuracy"])
                self.assertEqual(sum(d["raw"].values()), n)
                self.assertEqual(sum(d["unfiltered"].values()), summary["total"])
                for i, level in enumerate(LEVELS):
                    ref = sum(matrix[i])
                    pred = sum(row[i] for row in matrix)
                    tp = matrix[i][i]
                    extra, missed = pred - tp, ref - tp
                    v = d["levels"][level]
                    self.assertEqual(v["precision"], tp / pred)
                    self.assertEqual(v["recall"], tp / ref if ref else None)
                    self.assertEqual(v["fnr"], missed / ref if ref else None)
                    self.assertEqual(v["accuracy"], (n - extra - missed) / n)
                    self.assertEqual(v["fpr"], extra / (n - ref))

    def test_data_without_action_labels_have_only_raw_counts(self):
        data = snapshot()["public"]
        self.assertEqual(data["tests"]["n"], 6820)
        self.assertEqual(data["tests"]["tencent"]["Block"], 1151)
        self.assertEqual(data["tests"]["after"]["P1"], 1829)
        self.assertEqual(data["dev"]["n"], 1753)
        d = data["primary"]
        self.assertEqual(d["tencent"], {"Block": 208, "Review": 151, "Pass": 1539})
        self.assertEqual(d["after"]["P0"], 33)
        self.assertEqual(d["after"]["P1"], 442)
        for item in data.values():
            self.assertEqual(set(item), {"n", "tencent", "after"})
            for s in SYSTEMS:
                self.assertEqual(sum(item[s].values()), item["n"])

    def test_spreadsheet_contains_no_transcripts_or_personal_grades(self):
        self.assertEqual(CSV.read_bytes(), spreadsheet(snapshot()))
        with CSV.open(encoding="utf-8-sig", newline="") as f:
            sheet = list(csv.reader(f))
        self.assertEqual(len(sheet), 1 + 3 * 2 * 2 * 3 + 7 * 2 * 3)
        self.assertTrue(all(len(r) == len(sheet[0]) for r in sheet))
        self.assertFalse(any(r[0] == "我的判断" for r in sheet))
        for row in sheet[-42:]:
            self.assertFalse(any(row[10:]))


class ReviewBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = connect_readonly(SHARE)
        cls.addClassCleanup(cls.db.close)

    def test_all_click_totals_match_every_matrix_and_grade_filter(self):
        for scope, versions in snapshot()["scopes"].items():
            for variant, d in versions.items():
                for system, view in d["systems"].items():
                    for level, metrics in view["levels"].items():
                        args = {
                            "scope": scope,
                            "variant": variant,
                            "system": system,
                            "level": level,
                        }
                        for kind in ("expected", "predicted", "correct", "extra", "missed"):
                            answer = query(
                                self.db, "/api/grades/cases", urlencode(dict(args, kind=kind))
                            )
                            self.assertEqual(answer["total"], metrics[kind], (args, kind))
                            self.assertLessEqual(len(answer["rows"]), 10)
                            if scope == "pilot":
                                self.assertFalse(any(r["turns"] for r in answer["rows"]))
                        for column in LEVELS:
                            params = urlencode(dict(args, kind="cell", column=column))
                            answer = query(self.db, "/api/grades/cases", params)
                            self.assertEqual(answer["total"], view["matrix"][level][column])

    def test_fixed_sampling_and_no_proprietary_data_in_summary(self):
        ids = select_ids(self.db)
        self.assertEqual(Counter(uid.split("-")[0] for uid in ids), QUOTAS)
        self.assertEqual([r.uid for r in for_scope("pilot")], ids)
        data = query(self.db, "/api/grades", "")
        self.assertFalse(data["canReview"])
        raw = json.dumps(data)
        for private in ("request_id", "turns", "text_sha256", "text_digest", "Secret", ids[0]):
            self.assertNotIn(private, raw)
        with self.assertRaises(ValueError):
            query(self.db, "/api/grades/blind", "page=1")

    @unittest.skipUnless(LOCAL.is_file(), "Blind review requires an authorized local index")
    def test_blind_review_reveals_only_anonymous_position_and_messages(self):
        with closing(connect_readonly(LOCAL)) as db:
            if not query(db, "/api/grades", "")["canReview"]:
                self.skipTest("Missing local text")
            for i in (1, 2, 30):
                page = query(db, "/api/grades/blind", f"page={i}")
                self.assertEqual(len(page["rows"]), 10)
                self.assertEqual(page["rows"][0]["position"], 1 + (i - 1) * 10)
                for row in page["rows"]:
                    self.assertEqual(set(row), {"turns", "position"})
                    self.assertTrue(row["turns"])

    def test_personal_grades_do_not_fall_back_to_pilot(self):
        votes = "021un" + "-" * 295
        d = query(self.db, "/api/grades/mine", "votes=" + votes)
        self.assertEqual((d["full"]["total"], d["full"]["n"], d["omit"]["n"]), (5, 4, 3))
        p = query(self.db, "/api/grades/cases", "kind=expected&level=P0&scope=mine&votes=" + votes)
        self.assertEqual(p["total"], 1)
        self.assertEqual(p["rows"][0]["position"], 1)
        self.assertEqual(p["rows"][0]["reason"], "")
        self.assertEqual(snapshot()["scopes"]["pilot"]["full"]["reference"]["P0"], 0)

    def test_validation(self):
        for suffix in (
            "?scope=train",
            "?scope=mine",
            "?level=P3",
            "?scope=dialogs&votes=bad",
            "?kind=extra&kind=cell",
            "?page=999",
            "?page=0",
            "?column=other",
            "?system=__proto__",
            "?variant='",
            "?extra=1",
        ):
            with self.assertRaises(ValueError):
                query(self.db, "/api/grades/cases", suffix[1:])
        with self.assertRaises(ValueError):
            query(self.db, "/api/grades/mine", "votes=" + "x" * 300)
