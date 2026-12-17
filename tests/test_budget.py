"""No SDK calls. Validate cost controls, retry policy and immutable input identity."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from yujing.benchmark.cloud import BudgetError, Ledger, reserve_interactive, send_one
from yujing.benchmark.dataset import content, safe_turns
from yujing.datasets.schema import fingerprint
from yujing.tencent import CloudError


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "log.sqlite3"

    def test_parallel_budget(self):
        ledger = Ledger(self.path, 3)

        def submit(i):
            try:
                return ledger.reserve("holdout", str(i), "a", "test")
            except BudgetError:
                return None

        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(len([r for r in pool.map(submit, range(40)) if r]), 3)
        with self.assertRaises(BudgetError):
            Ledger(self.path, 12900)
        with self.assertRaises(BudgetError):
            Ledger(self.path, 3).reserve("dev", "new", "b", "test")

    def test_errors_count_and_success_is_reused(self):
        ledger = Ledger(self.path, 3)
        item = ("nextdev", "val", fingerprint("测试"), "测试")
        with patch(
            "yujing.benchmark.cloud.moderate",
            side_effect=[CloudError("模拟超时"), {"suggestion": "Review"}],
        ) as send:
            self.assertEqual(
                [send_one(item, None, "p", ledger) for _ in range(3)], ["error", "ok", "cached"]
            )
            self.assertEqual(send.call_count, 2)
        with self.assertRaises(BudgetError):
            ledger.reserve("nexttrain", "x", "a", "p")
        with self.assertRaises(BudgetError):
            send_one(("dev", "x", "invalid", "测试"), None, "p", ledger)
        ledger.pin("service", "a")
        with self.assertRaises(BudgetError):
            ledger.pin("service", "b")
        self.assertEqual(sum(x[2] for x in ledger.progress()), 2)
        self.assertNotIn("测试".encode(), self.path.read_bytes())

    def test_manual_and_batch_share_limit(self):
        ledger = Ledger(self.path, 40)
        with patch("yujing.benchmark.cloud.MAX_ATTEMPTS", 4):
            reserve_interactive(self.path)
            ledger.reserve("dev", "one", "d", "x")
            with self.assertRaises(BudgetError):
                reserve_interactive(self.path)
            with self.assertRaises(BudgetError):
                ledger.reserve("dev", "two", "d", "x")

    def test_roles(self):
        self.assertEqual(content(safe_turns(["昵称：想回家"])), "想回家")
        self.assertEqual(
            content(safe_turns(["一：你好", "二：123456789", "一：晚安"])),
            "A：你好\\nB：[号码]\\nA：晚安".replace("\\n", "\n"),
        )
