"""Publication guarantees, reproducible review deck and audit with no private data."""

import json
import unittest
from contextlib import closing

from yujing.datasets.schema import PARTITIONS, SHARE, search_text
from yujing.evaluation.verify import verify, verify_splits
from yujing.web.catalog import connect, query
from yujing.web.draw import draw


class SnapshotTests(unittest.TestCase):
    def test_frozen_coverage(self):
        with closing(connect(SHARE)) as db:
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0], "ok")
            stats = verify_splits(db)
            self.assertEqual(sum(stats.values()), 35213)
            self.assertEqual(
                (stats["holdout"], stats["nextdev"], stats["nexttrain"]), (2511, 1239, 11783)
            )
            self.assertEqual(len(list(db.execute("SELECT * FROM upstream"))), 32)
            self.assertEqual(stats, query("/api/catalog/meta", database=SHARE)["stats"])
            for payload, search in db.execute(
                "SELECT payload,search FROM samples WHERE json_extract(payload,'$.public')=1"
            ):
                row = json.loads(payload)
                self.assertNotIn("turns", row)
                self.assertNotIn("memo", row)
                self.assertEqual(search, search_text(row))
                if row["split"] in PARTITIONS:
                    self.assertFalse(row.keys() & {"before", "enhanced", "after"})

    def test_published_scores(self):
        results = verify()
        self.assertEqual([x["fn"] for x in results["微博骚扰"]], [14, 180])
        self.assertEqual([x["fp"] for x in results["合成风险"]], [54, 8])
        self.assertEqual(
            results["等召回诊断"],
            {"before": {"tp": 270, "fp": 168}, "enhanced": {"tp": 270, "fp": 190}},
        )

    def test_complete_draw(self):
        with closing(connect(SHARE)) as db:
            first = draw(db, {})
            self.assertEqual(first["rows"][0]["id"], "chifraud-0111375")
            self.assertEqual(sum(r["count"] > 1 for r in first["rows"]), 3)
            ids = []
            for n in range(1, first["rounds"] + 1):
                rows = draw(db, {"round": str(n)})["rows"]
                self.assertTrue(0 < len(rows) <= 10)
                ids.extend(r["id"] for r in rows)
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(
                set(ids), {r[0] for r in db.execute("SELECT id FROM samples WHERE split='holdout'")}
            )
            self.assertTrue(all(r["count"] > 1 for r in draw(db, {"pool": "conversation"})["rows"]))
