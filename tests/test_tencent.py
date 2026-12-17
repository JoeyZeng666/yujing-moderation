"""No-network tests. Only the explicit Tencent action can send a single short input."""

import base64
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from yujing.tencent import CloudError, Settings, Tencent, _result, moderate, sdk_installed


class CloudTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.csv = Path(tmp.name) / "key.csv"
        self.csv.write_text(
            "SecretId,SecretKey\nsample-test-id,unit-test-secret\n", encoding="utf-8-sig"
        )
        self.settings = Settings("ap-guangzhou", "", self.csv)

    def test_config_not_secret_and_no_silent_fallback(self):
        self.assertEqual(self.settings.credentials(), ("sample-test-id", "unit-test-secret", ""))
        self.assertNotIn("unit-test-secret", repr(self.settings))
        os.environ["TENCENTCLOUD_SECRET_ID"] = "example"
        with self.assertRaises(CloudError):
            self.settings.credentials()
        os.environ["TENCENTCLOUD_SECRET_KEY"] = "key"
        os.environ["TENCENTCLOUD_SESSION_TOKEN"] = "sts"
        self.assertEqual(self.settings.credentials(), ("example", "key", "sts"))

    def test_availability_needs_the_actual_sdk_and_does_not_read_keys(self):
        with patch("yujing.tencent._from_csv") as read, patch("yujing.tencent.find_spec") as lookup:
            lookup.side_effect = [object(), None]
            self.assertFalse(self.settings.available())
            lookup.side_effect = ModuleNotFoundError()
            self.assertFalse(self.settings.available())
            lookup.side_effect = None
            lookup.return_value = object()
            self.assertTrue(self.settings.available())
            read.assert_not_called()

    def test_malformed_csv(self):
        for raw in ["", "SecretId,SecretKey\njust-one\n", "SecretId,SecretKey\nk,s\nx,y\n"]:
            self.csv.write_text(raw, encoding="utf-8")
            with self.assertRaises(CloudError):
                self.settings.credentials()

    def test_partial_info_does_not_turn_into_a_pass(self):
        raw = SimpleNamespace(Suggestion=None, RequestId="fixture-id")
        with self.assertRaises(CloudError):
            _result(raw, 0.12, "ap-guangzhou")
        for case in ["", None, "A：你好\n未署名", "超" * 361]:
            with self.assertRaises(ValueError):
                moderate(case, self.settings)

    def test_gate_rejects_parallel_calls(self):
        with patch.object(Settings, "load", return_value=self.settings):
            t = Tencent()
        with t.guard, self.assertRaises(TimeoutError):
            t.check("测试")

    @unittest.skipUnless(sdk_installed(), "optional SDK")
    def test_sdk_envelope_and_safe_error(self):
        from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
            TencentCloudSDKException,
        )
        from tencentcloud.tms.v20201229 import tms_client

        detail = SimpleNamespace(
            Label="Abuse",
            SubLabel="PersonalAttack",
            Score=82,
            Suggestion="Review",
            Keywords=["hidden"],
        )
        raw = SimpleNamespace(
            **vars(detail), RequestId="fixture-1", BizType="0", DetailResults=[detail]
        )
        with patch.object(tms_client.TmsClient, "TextModeration", return_value=raw) as send:
            text = "小林：在吗？\n小何：在呀"
            reply = moderate(text, self.settings)
            self.assertEqual(send.call_count, 1)
            req = send.call_args.args[0]
            self.assertEqual(base64.b64decode(req.Content).decode(), text)
            self.assertIsNone(req.BizType)
            self.assertEqual(reply["score"], 82)
            self.assertNotIn("Keywords", str(reply))
            self.assertNotIn("hidden", str(reply))
            self.assertNotIn("overall_level", reply)
            send.side_effect = TencentCloudSDKException(
                "AuthFailure.SignatureFailure", "unit-test-secret", "trace-test"
            )
            with self.assertRaises(CloudError) as raised:
                moderate(text, self.settings)
            self.assertIn("trace-test", str(raised.exception))
            self.assertNotIn("unit-test-secret", str(raised.exception))
