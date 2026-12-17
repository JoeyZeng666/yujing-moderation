"""Test loopback HTTP end to end with an injected predictor and no model downloads."""

import json
import unittest
from http.client import HTTPConnection
from threading import Thread
from unittest.mock import patch

from yujing.datasets.schema import SHARE
from yujing.inference.runtime import ModelInfo
from yujing.web.server import ASSETS, Server


class LocalHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = Server(0, database=SHARE)
        thread = Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 3)
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def call(self, path, body=None, headers=None, *, expect=200):
        http = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(http.close)
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body).encode()
        http.request(
            "GET" if body is None else "POST",
            path,
            body,
            {"Content-Type": "application/json", **(headers or {})},
        )
        res = http.getresponse()
        self.assertEqual(res.status, expect, path)
        self.assertEqual(res.getheader("Cache-Control"), "no-store")
        data = res.read()
        if "application/json" in res.getheader("Content-Type"):
            return json.loads(data)
        return data

    def test_registered_assets_and_boundaries(self):
        for key in ASSETS:
            self.assertTrue(self.call(key), key)
        for path in [
            "/../data/reference.sqlite3",
            "/data/messages.xlsx",
            "/data/reference.sha256",
            "/local.toml",
            "/SecretKey.csv",
            "/.cache/catalog.sqlite3",
            "/.env",
            "/.cache/runtime/local-8766.key",
            "/models/enhanced/tuned.safetensors",
            "/api/influence",
            "/api/other",
        ]:
            self.call(path, expect=404)
        self.call("/", headers={"Host": "example.org"}, expect=403)
        self.call("/api/status", headers={"Origin": "https://example.org"}, expect=403)
        self.call("/internal/quit", {}, expect=403)

    def test_report_is_read_only(self):
        self.assertEqual(self.call("/api/status")["mode"], "report")
        self.call("/api/judge", {"text": "你好"}, expect=503)
        self.assertFalse(self.call("/api/status")["loaded"])

    def test_comparison_is_lazy_and_uses_the_same_conversation(self):
        with (
            patch.object(self.server, "backend", "cpu"),
            patch.object(self.server, "session", None),
            patch("yujing.web.server.create_predictor") as factory,
        ):
            for bad in [
                b"[]",
                b"{",
                {"text": ""},
                {"text": "哈" * 361},
                {"text": "早", "version": "initial"},
            ]:
                self.call("/api/judge", bad, expect=400)
            self.call("/api/judge", b"x" * 12001, expect=413)
            self.call("/api/judge", b"x", {"Content-Type": "text/plain"}, expect=415)
            factory.assert_not_called()
            fake = factory.return_value
            fake.info = ModelInfo("fixture", "cpu")
            fake.predict.side_effect = lambda stage, turns: {"label": stage, "turns": turns}
            body = {"text": "小吴：周末一起去吗？\n小马：好呀。"}
            for _ in range(2):
                result = self.call("/api/judge", body)
                self.assertEqual(
                    set(result), {"before", "after", "model", "before_ms", "after_ms", "total_ms"}
                )
                self.assertEqual(result["before"]["turns"], result["after"]["turns"])
                self.assertEqual(len(result["after"]["turns"]), 2)
            self.assertTrue(self.call("/api/status")["loaded"])
            factory.assert_called_once_with("cpu")
            self.assertEqual(
                [c.args[0] for c in fake.predict.call_args_list], ["before", "after"] * 2
            )

    def test_cloud_only_on_explicit_opt_in(self):
        from unittest.mock import Mock

        from yujing.tencent import CloudError, Settings, Tencent

        self.call("/api/tencent", {"text": "测试", "confirm": True}, expect=503)
        cloud = Mock(spec=Tencent)
        cloud.config = Mock(spec=Settings)
        cloud.config.available.return_value = True
        cloud.check.return_value = {"suggestion": "Pass", "label": "Normal", "score": 0}
        with (
            patch.object(self.server, "backend", "cpu"),
            patch.object(self.server, "tencent", cloud),
        ):
            self.call("/api/status")
            self.call("/api/tencent", {"text": "测试"}, expect=400)
            self.call("/api/tencent", {"text": "测试", "confirm": 1}, expect=400)
            self.call("/api/tencent", {"text": "测试", "confirm": True, "extra": True}, expect=400)
            self.call(
                "/api/tencent",
                {"text": "测试", "confirm": True},
                {"Origin": "https://other.local"},
                expect=403,
            )
            self.call(
                "/api/tencent",
                {"text": "测试", "confirm": True},
                {"Content-Type": "text/plain"},
                expect=415,
            )
            cloud.check.assert_not_called()
            self.assertEqual(
                self.call("/api/tencent", {"text": "测试", "confirm": True})["suggestion"], "Pass"
            )
            cloud.check.assert_called_once_with("测试")
            cloud.check.side_effect = CloudError("鉴权未通过")
            self.assertEqual(
                self.call("/api/tencent", {"text": "测试", "confirm": True}, expect=502)["error"],
                "鉴权未通过",
            )

    def test_workbook_reload_only_uses_the_configured_local_source(self):
        path = "/api/workbook/reload"
        header = {"X-Workbook": "reload"}
        self.call(path, b"", header, expect=404)
        with patch.object(self.server, "database", None), patch("yujing.web.server.sync") as sync:
            self.call(path, b"", expect=400)
            self.call(path, {"path": "other.xlsx"}, header, expect=400)
            self.call(path, b"", {**header, "Origin": "https://other.local"}, expect=403)
            sync.assert_not_called()
            sync.side_effect = ValueError("第 9 行，样本编号重复。")
            self.assertIn("第 9 行", self.call(path, b"", header, expect=422)["error"])
            sync.side_effect = None
            sync.return_value = {"rows": 120, "reviewed": {"holdout": 8}}
            self.assertEqual(self.call(path, b"", header)["rows"], 120)
            self.assertEqual(self.server.excel_error, "")
            sync.assert_called_with()

    def test_catalog_bounded_pages(self):
        meta = self.call("/api/catalog/meta")
        for key, total in meta["stats"].items():
            page = self.call("/api/catalog?split=" + key)
            self.assertEqual(total, page["total"])
            self.assertEqual((len(page["rows"]), page["size"]), (20, 20))
        final = self.call("/api/catalog?split=holdout&page=99999")
        self.assertEqual((final["page"], len(final["rows"])), (126, 11))
        for filters, total in [
            ("holdout&length=many", 398),
            ("test&part=challenge&result=fp", 8),
            ("test&part=challenge&result=fn", 12),
            ("real&part=sccd&result=fn", 180),
            ("variants&form=changed", 200),
            ("nextdev&part=tele", 280),
        ]:
            self.assertEqual(self.call("/api/catalog?split=" + filters)["total"], total)

    def test_invalid_catalog_parameters(self):
        for qs in [
            "size=100000",
            "page=0",
            "page=-1",
            "split=unknown",
            "split=train&part=dev",
            "length=0",
            "q=a&q=b",
            "topic=no",
            "q=" + "x" * 101,
        ]:
            self.call("/api/catalog?" + qs, expect=400)
        for qs in ["round=-1", "round=253", "pool=dev", "pool=train", "size=1000"]:
            self.call("/api/draw?" + qs, expect=400)

    def test_replay_uses_one_model_and_loads_one_at_a_time(self):
        index = self.call("/api/examples")
        self.assertEqual(len(index), 180)
        for i in (0, 90, 179):
            self.assertEqual(set(index[i]["after"]), {"overall_level"})
            row = self.call("/api/examples?seq=" + str(i))
            self.assertEqual(row["id"], index[i]["id"])
            self.assertEqual(
                set(row), {"id", "split", "group", "turns", "before", "after", "expected"}
            )
            self.assertIn("categories", row["after"])
        self.call("/api/examples?seq=180", expect=400)
