"""Checks for the public package, avoiding model downloads and cloud services."""

import hashlib
import json
import tempfile
import threading
import unittest
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

from yujing.datasets.manifests import cell, verify
from yujing.domain.text import parse
from yujing.evaluation.performance import check_run
from yujing.evaluation.performance import verify as verify_timings
from yujing.files import digest, loads
from yujing.inference.service import Service
from yujing.paths import OUT, ROOT
from yujing.tools.install import NOTICES, unpack


class PublishedData(unittest.TestCase):
    def test_frozen_inputs(self):
        pinned = loads(OUT / "view/selection.lock.json")
        for name, sha in pinned["files"].items():
            self.assertEqual(digest(ROOT / name), sha, name)
        verify()

    def test_display_fields_never_execute_as_formulas(self):
        for value in ("=1+1", "  -007", "\t@SUM(A1)", " +cmd"):
            with self.assertRaises(ValueError):
                cell(value)

    def test_load_measurements(self):
        self.assertEqual(verify_timings(), 53760)
        row = loads(OUT / "performance/cpu-short.json")["runs"][0]
        row["median_ms"] += 1
        levels = [None] * 96
        for i, _, grade in row["samples"]:
            levels[i] = grade
        row["grade_mismatches"] = 0
        with self.assertRaisesRegex(ValueError, "耗时"):
            check_run(row, levels, 3)

    def test_installation_rejects_extras_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "bundle.zip"
            model = b"test-only"
            info = {"sha256": hashlib.sha256(model).hexdigest(), "files": {}}
            files = {
                "model.safetensors": model,
                "release.json": json.dumps(info).encode(),
                **{k: v.read_bytes() for k, v in NOTICES.items()},
            }
            for patch in (
                {},
                {"../unsafe": b""},
                {"NOTICE.md": b"changed"},
                {"model.safetensors": b"bad"},
            ):
                with ZipFile(source, "w") as archive:
                    for name, data in (files | patch).items():
                        archive.writestr(name, data)
                with tempfile.TemporaryDirectory(dir=root) as work:
                    target = Path(work) / "test"
                    if not patch:
                        unpack(source, target, info)
                        self.assertEqual((target / "model.safetensors").read_bytes(), model)
                    else:
                        with self.assertRaises(ValueError):
                            unpack(source, target, info)
            self.assertFalse((root / "unsafe").exists())


class SingleModelApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def submit(text):
            f = Future()
            turns = parse(text)
            f.set_result({"speaker": turns[-1].split("：", 1)[0], "turn_count": len(turns)})
            return f

        predictor = Mock()
        predictor.submit.side_effect = submit
        cls.server = Service(0, predictor)
        thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        thread.start()
        cls.addClassCleanup(thread.join, 3)
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

    def send(self, data, path="/predict", **headers):
        body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)) as conn:
            conn.request("POST", path, body, {"Content-Type": "application/json", **headers})
            with conn.getresponse() as response:
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                return response.status, json.loads(response.read())

    def test_concurrent_clients(self):
        with ThreadPoolExecutor(4) as pool:
            tasks = [
                pool.submit(self.send, {"text": f"甲：你好\n发言人{i}：早上好"}) for i in range(12)
            ]
            for i, job in enumerate(tasks):
                self.assertEqual(job.result(), (200, {"speaker": f"发言人{i}", "turn_count": 2}))

    def test_rejects_unsupported_requests(self):
        body = {"text": "下午好"}
        self.assertEqual(self.send(body, Host="example.test")[0], 403)
        self.assertEqual(self.send(body, Origin="https://example.test")[0], 403)
        self.assertEqual(self.send(body, path="/api/tencent")[0], 404)
        self.assertEqual(self.send(body, **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.send(b"x" * 17000)[0], 413)
        for item in (
            b"\xff",
            b"[",
            [],
            {},
            {"text": False},
            {"text": ""},
            {"text": "x", "admin": True},
        ):
            self.assertEqual(self.send(item)[0], 400)
