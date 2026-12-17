"""Exercise download integrity without contacting a network or importing torch."""

import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from yujing.tools.weights import Asset, assets, transfer, verify_selected


class Response(io.BytesIO):
    def __init__(self, data, code=200, start=None):
        super().__init__(data)
        self.status = code
        self.headers = {} if start is None else {"Content-Range": f"bytes {start}-5/6"}


class Weights(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.part = self.root / "model.part"
        self.asset = Asset(
            self.root / "model",
            "https://example.org/model",
            hashlib.sha256(b"abcdef").hexdigest(),
            6,
        )

    def test_pins(self):
        verify_selected()
        release = assets()
        self.assertEqual(len(release), 21)
        self.assertTrue(all(a.url.startswith("https://huggingface.co/") for a in release))

    def test_disallowed_manifest(self):
        path = self.root / "manifest.json"
        for name, url in [
            ("models/kev/../../any", assets()[0].url),
            ("models/qwen/model", "https://example.org/model"),
        ]:
            path.write_text(json.dumps([[name, url, "a" * 64, 10]]), encoding="utf-8")
            with self.assertRaises(ValueError):
                assets(path, self.root)

    def test_resume_and_ignored_range(self):
        for response in [Response(b"def", 206, 3), Response(b"abcdef")]:
            self.part.write_bytes(b"abc")
            opener = Mock(return_value=response)
            transfer(self.asset, self.part, opener)
            self.assertEqual(opener.call_args.args[0].get_header("Range"), "bytes=3-")
            self.assertEqual(self.asset.path.read_bytes(), b"abcdef")
            self.assertFalse(self.part.exists())

    def test_invalid_responses_cannot_replace_existing_file(self):
        self.asset.path.write_bytes(b"old")
        for response in [
            Response(b"ef", 206, 4),
            Response(b"badbad"),
            Response(b"1234567"),
            Response(b"ab"),
        ]:
            self.part.write_bytes(b"abc")
            with self.assertRaises((ValueError, OSError)):
                transfer(self.asset, self.part, Mock(return_value=response))
            self.assertEqual(self.asset.path.read_bytes(), b"old")
