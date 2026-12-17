"""Exercise the real row validation and SQLite transaction without touching the private file."""

import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from yujing.datasets.business import business_row
from yujing.datasets.schema import SHARE, connect_readonly, fingerprint, row_digest
from yujing.datasets.workbook import import_reference, index_copy, read_book, sync
from yujing.files import digest
from yujing.training.data import fitting_rows
from yujing.web.catalog import query

COLUMNS = [
    "样本编号",
    "组号",
    "对话内容",
    "涉政",
    "色情",
    "骚扰",
    "诈骗",
    "信息不足",
    "复核意见",
    "备注",
]


def sample(
    uid="biz-1",
    group="custom-a",
    text="小林：十点半可以开会吗？\n小海：再晚一点可以吗？",
    review="标注合理",
):
    return [uid, group, text, "无关", "无关", "无关", "无关", "否", review, ""]


class Sheet:
    def __init__(self, name, rows):
        self.title = name
        self.rows = [COLUMNS, *rows]
        self.max_row = len(self.rows)
        self.max_column = len(COLUMNS)

    def reset_dimensions(self):
        pass

    def iter_rows(self, min_row):
        for values in self.rows[min_row - 1 :]:
            yield [
                SimpleNamespace(value=v, data_type="f" if str(v).startswith("=") else "s")
                for v in values
            ]


class Workbook(dict):
    @property
    def sheetnames(self):
        return list(self)


class DataTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / "cache.sqlite3"

    def load(self, **sheets):
        with index_copy(SHARE, self.output) as (db, meta):
            meta["workbook"] = read_book(
                db, Workbook({k: Sheet(k, v) for k, v in sheets.items()}), meta
            )

    def test_business_examples_separate_from_frozen_and_train(self):
        other = sample("biz-2", "custom-b", "小周：不要再发了。\n小高：我偏发，你拿我怎样？")
        other[5] = "P1"
        other[9] = "标注者的本地备注"
        dev = sample("biz-3", "custom-c", "下午聚会换个位置吧。")
        incomplete = sample("biz-4", "custom-a", "今晚吃饭吗？")
        incomplete[3] = None
        unapproved = sample("biz-5", "custom-a", "改天再说。", review="标签存疑")
        self.load(业务测试=[other], 业务验证=[dev], 业务训练=[sample(), incomplete, unapproved])
        with closing(connect_readonly(self.output)) as db:
            self.assertEqual([r["id"] for r in fitting_rows(db, "custom_train")], ["biz-1"])
            self.assertEqual([r["id"] for r in fitting_rows(db, "custom_dev")], ["biz-3"])
            for denied in ["holdout", "custom_test", "nexttrain", "test", "real"]:
                with self.assertRaises(ValueError):
                    fitting_rows(db, denied)
        rows = query("/api/catalog", "split=custom_test&review=done&grade=P1", database=self.output)
        self.assertEqual(rows["total"], 1)
        self.assertEqual(rows["rows"][0]["risks"], {"骚扰": "P1"})
        self.assertEqual(rows["rows"][0]["memo"], other[9])
        self.assertEqual(rows["rows"][0]["excel_row"], 2)
        self.assertEqual(
            query("/api/catalog", "split=holdout", database=self.output)["total"], 2511
        )
        self.assertEqual(
            query("/api/catalog", "split=custom_train&grade=UNLABELED", database=self.output)[
                "total"
            ],
            1,
        )
        self.assertEqual(
            query("/api/catalog", "split=custom_train&review=标签存疑", database=self.output)[
                "total"
            ],
            1,
        )

    def test_bad_rows_are_atomic(self):
        self.load(业务测试=[sample()])
        old = digest(self.output)
        for data, error in [
            (
                {"业务验证": [sample()], "业务训练": [sample("biz-2", text="新的业务对话")]},
                "同一组号",
            ),
            (
                {
                    "业务测试": [
                        sample(),
                        sample("biz-2", "other", "A:十点半可以开会吗\nB:再晚一点可以吗？"),
                    ]
                },
                "正文",
            ),
            ({"业务测试": [sample(), sample(text="编号重复")]}, "编号"),
            ({"业务测试": [sample(text="=SUM(1,2)")]}, "公式"),
            ({"业务测试": [sample(review="直接拦截")]}, "复核意见"),
            ({"业务测试": [sample(text="")]}, "请输入"),
            ({"测试集": [sample()]}, "缺少原始分区"),
        ]:
            with self.subTest(error=error), self.assertRaisesRegex(ValueError, error):
                self.load(**data)
            self.assertEqual(digest(self.output), old)
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_official_text_cannot_be_reintroduced(self):
        with closing(connect_readonly(SHARE)) as db:
            item = json.loads(
                db.execute("SELECT payload FROM samples WHERE part='challenge' LIMIT 1").fetchone()[
                    0
                ]
            )
        with self.assertRaisesRegex(ValueError, "基准样本重复"):
            self.load(业务测试=[sample(text="\n".join(item["turns"]))])

    def test_protected_fields_and_precision(self):
        a = {
            "样本编号": "x-10",
            "类别": "骚扰",
            "分数": 0.8200000000000001,
            "对话内容（按发言顺序）": "A：测试",
        }
        b = {**a, "分数": 0.82, "复核意见": "标签存疑", "备注": "需要核实"}
        self.assertEqual(row_digest(a), row_digest(b))
        self.assertNotEqual(row_digest(a), row_digest({**b, "类别": "诈骗"}))
        import sqlite3

        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE samples (id TEXT,split TEXT,search TEXT,payload TEXT)")
            db.execute("CREATE TABLE frozen (id TEXT,body TEXT,row_hash TEXT)")
            record = {"id": "x-10", "source": "a", "family": "case"}
            db.execute("INSERT INTO samples VALUES ('x-10','holdout','',?)", (json.dumps(record),))
            db.execute(
                "INSERT INTO frozen VALUES ('x-10',?,?)", (fingerprint("A：测试"), row_digest(a))
            )
            for key in ["类别", "对话内容（按发言顺序）"]:
                with self.assertRaisesRegex(ValueError, "冻结"):
                    import_reference(db, "holdout", 6, {**b, key: "错误"})
            self.assertTrue(import_reference(db, "holdout", 6, b))
            with self.assertRaisesRegex(ValueError, "重复"):
                import_reference(db, "holdout", 7, b)
            saved = json.loads(db.execute("SELECT payload FROM samples").fetchone()[0])
            self.assertEqual((saved["review"], saved["memo"]), ("标签存疑", "需要核实"))

    def test_workbook_changed_during_validation(self):
        source = self.output.parent / "invalid.xlsx"
        source.write_bytes(b"not a real workbook")

        def mock_loader(path, db, meta):
            path.write_bytes(b"changed")
            return {}

        with (
            patch("yujing.datasets.workbook.load_book", side_effect=mock_loader),
            self.assertRaisesRegex(ValueError, "重新保存"),
        ):
            sync(source, target=self.output)
        self.assertFalse(self.output.exists())

    def test_unknown_not_negative(self):
        x = dict(zip(COLUMNS, sample(), strict=True))
        self.assertEqual(business_row("业务测试", 2, {**x, "信息不足": "是"})["grade"], "UNKNOWN")
        self.assertEqual(business_row("业务测试", 2, {**x, "涉政": "仅相关"})["grade"], "NONE")
        self.assertEqual(business_row("业务测试", 2, {**x, "涉政": None})["grade"], "UNLABELED")
        self.assertEqual(
            business_row("业务测试", 2, {**x, "诈骗": "P0", "骚扰": "P1"})["grade"], "P0"
        )
        with self.assertRaises(ValueError):
            business_row("业务测试", 2, {**x, "骚扰": "Pass"})
