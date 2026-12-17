"""Free, offline verification of checked-in outcomes and the optional local model bundle."""

from __future__ import annotations

import json
import tempfile
import unittest
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from yujing.datasets.schema import SHARE, connect_readonly
from yujing.evaluation.competition import INDEX, REPORT, verify_report
from yujing.inference.release import decision
from yujing.tools.install import unpack
from yujing.web.catalog import query


class AssetTests(unittest.TestCase):
    def test_bundle_checks_file_list_and_digest_before_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = b"small test"
            info = {"sha256": sha256(data).hexdigest(), "files": {}}
            path = root / "bundle.zip"
            for name, extra, body in (
                ("ok", False, data),
                ("bad", False, b"bad"),
                ("escape", True, data),
            ):
                with ZipFile(path, "w") as f:
                    f.writestr("release.json", json.dumps(info))
                    f.writestr("model.safetensors", body)
                    if extra:
                        f.writestr("../bad.txt", b"bad")
                if name == "ok":
                    unpack(path, root / name, info)
                    self.assertEqual((root / name / "model.safetensors").read_bytes(), data)
                else:
                    with self.assertRaises(ValueError):
                        unpack(path, root / name, info)
                self.assertFalse((root / "bad.txt").exists())

    def test_threshold_does_not_change_grade_order(self):
        p = [[0.5, 0.1, 0.1, 0.22, 0.08]] * 4 + [[1, 0, 0, 0, 0]]
        for t, expected in [(0.3, "P1"), (0.8, "NONE")]:
            out = decision(p, ["A：在吗"], t, "test")
            self.assertEqual(out["overall_level"], expected)
            self.assertEqual(out["categories"]["涉政"]["raw_risk_score"], 0.4)
            self.assertAlmostEqual(
                out["categories"]["涉政"]["risk_score"],
                0.4 * (1 - t) / (0.4 * (1 - t) + 0.6 * t),
                places=6,
            )


class CompetitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.metrics = verify_report()

    def get(self, qs):
        page = query("/api/catalog", qs, database=SHARE)
        self.assertLessEqual(len(page["rows"]), 20)
        return page

    def test_primary_and_redaction_filters(self):
        for scope in ["primary", "uniform", "uniform_web", "social", "reply", "web", "bully"]:
            result = self.metrics[scope]
            for compare, key, err in [
                ("local_fp", "after", "fp"),
                ("cloud_fn", "tencent", "fn"),
                ("cloud_win", "paired", "cloud_only"),
            ]:
                data = self.get(f"split=holdout&scope={scope}&compare={compare}")
                self.assertEqual(data["total"], result[key][err], scope)
                for r in data["rows"]:
                    self.assertIn("v2", r)
                    if r["set"] == "chifraud":
                        self.assertIn("uniform", r)
            self.assertEqual(self.get("split=holdout&scope=" + scope)["total"], result["n"])
        for bad in ["notareal", "all OR 1=1"]:
            with self.assertRaises(ValueError):
                self.get("split=holdout&compare=" + bad)

    def test_sources_are_not_all_used(self):
        for key, n in [("nexttrain", 5783), ("train", 3759)]:
            self.assertEqual(self.get(f"split={key}&compare=train")["total"], n)
        self.assertEqual(self.get("split=nextdev&compare=diagnostic")["total"], 280)
        self.assertEqual(self.get("split=nextdev&scope=ranked_sources")["total"], 959)
        self.assertEqual(self.get("split=nexttrain&part=tele&compare=train")["total"], 0)
        self.assertEqual(self.get("split=nexttrain&part=toxicn&compare=train")["total"], 0)

    def test_export_contains_decisions_without_transcripts_or_identifiers(self):
        self.assertTrue(REPORT.exists())
        with closing(connect_readonly(INDEX)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            for (raw,) in db.execute("SELECT payload FROM results"):
                obj = json.loads(raw)
                if "reason" in obj:
                    self.assertEqual(set(obj), {"purpose", "reason"})
                else:
                    self.assertEqual(
                        set(obj), {"purpose", "truth", "tencent", "before", "after", "low_fp"}
                    )
                    self.assertEqual(
                        set(obj["tencent"]), {"suggestion", "label", "sub_label", "score"}
                    )
                    for key in ["before", "after"]:
                        self.assertEqual(set(obj[key]), {"topics", "scores", "flags", "level"})
