"""Opt-in Tencent Cloud TMS. One explicit check sends one text and no account metadata."""

from __future__ import annotations

import base64
import csv
import os
import re
import time
from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path
from threading import Lock

from yujing.config import local_path, settings
from yujing.domain.text import parse

ENDPOINT = "tms.tencentcloudapi.com"
DECISIONS = {"Pass": "通过", "Review": "建议复核", "Block": "建议拦截"}
PROBE = "周末下午一起去公园散步吗？"
ERRORS = {
    "AuthFailure": "鉴权失败，请检查密钥和系统时间。",
    "UnauthorizedOperation": "当前密钥没有调用文本审核接口的权限。",
    "RequestLimitExceeded": "腾讯云已限流，请稍后再试。",
    "ResourceUnavailable": "请检查腾讯云文本审核的开通状态和可用额度。",
    "InvalidParameter": "请检查地域和策略编号。",
    "InvalidParameterValue": "请检查地域和策略编号。",
}


class CloudError(RuntimeError):
    """Only sanitized, user-facing messages may cross the HTTP boundary."""


def _safe_code(value) -> str:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z.0-9_-]{1,90}", value):
        return value
    return ""


def _from_csv(path: Path) -> tuple[str, str, str]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.DictReader(stream, strict=True)
            first = next(rows, {})
            if next(rows, None) is not None:
                raise CloudError("密钥文件应只包含一组凭据。")
            return tuple((first.get(k) or "").strip() for k in ("SecretId", "SecretKey", "Token"))
    except (OSError, UnicodeError, csv.Error):
        raise CloudError("无法读取腾讯云凭据文件，请检查本机配置。") from None


@dataclass(frozen=True)
class Settings:
    region: str
    policy: str
    path: Path | None

    @classmethod
    def load(cls) -> Settings:
        config = settings("tencent")
        file = os.getenv("YUJING_TENCENT_CSV") or config.get("credentials_file")
        return cls(
            os.getenv("TENCENTCLOUD_REGION") or config.get("region", "ap-guangzhou"),
            os.getenv("YUJING_TENCENT_BIZTYPE") or config.get("biz_type", ""),
            local_path(file) if file else None,
        )

    def credentials(self) -> tuple[str, str, str]:
        pair = (os.getenv("TENCENTCLOUD_SECRET_ID"), os.getenv("TENCENTCLOUD_SECRET_KEY"))
        if any(pair):
            if not all(pair):
                raise CloudError("腾讯云环境变量不完整，请同时设置 ID 和密钥。")
            return pair[0], pair[1], os.getenv("TENCENTCLOUD_SESSION_TOKEN", "")
        if self.path:
            value = _from_csv(self.path)
            if all(value[:2]):
                return value
        raise CloudError("请先在服务端配置腾讯云凭据。")

    def available(self) -> bool:
        """Report local configuration only. No file contents or network probe."""
        env = (os.getenv("TENCENTCLOUD_SECRET_ID"), os.getenv("TENCENTCLOUD_SECRET_KEY"))
        configured = all(env) if any(env) else self.path is not None and self.path.is_file()
        return configured and sdk_installed()


def sdk_installed() -> bool:
    """Namespace packages may have only the common SDK installed."""
    try:
        return all(
            find_spec(module) is not None
            for module in (
                "tencentcloud.common.credential",
                "tencentcloud.tms.v20201229.tms_client",
            )
        )
    except ImportError:
        return False


def _result(raw, elapsed: float, region: str) -> dict:
    decision = raw.Suggestion
    if decision not in DECISIONS or not _safe_code(raw.RequestId):
        raise CloudError("腾讯云没有返回有效的审核建议，请核对控制台调用记录。")
    # A sublabel confidence is not a project severity or violation probability.
    return {
        "provider": "Tencent Cloud TMS",
        "region": region,
        "suggestion": decision,
        "label": raw.Label or "",
        "sub_label": raw.SubLabel or "",
        "score": raw.Score,
        "elapsed_ms": round(elapsed * 1000, 1),
        "request_id": raw.RequestId,
        "biz_type": raw.BizType or "",
        "details": [
            {
                "label": item.Label or "",
                "sub_label": item.SubLabel or "",
                "suggestion": item.Suggestion or "",
                "score": item.Score,
            }
            for item in (raw.DetailResults or [])
        ],
    }


def moderate(text: str, config: Settings) -> dict:
    """Use the same input limits as Kev. Do not forward local labels, IDs or user profiles."""
    parse(text)
    try:
        from tencentcloud.common.credential import Credential
        from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
            TencentCloudSDKException,
        )
        from tencentcloud.common.profile.client_profile import ClientProfile
        from tencentcloud.tms.v20201229 import models, tms_client
    except ImportError:
        raise CloudError("请先安装 requirements/tencent.txt 中的腾讯云 SDK。") from None

    secret_id, secret_key, token = config.credentials()
    try:
        profile = ClientProfile()
        profile.httpProfile.endpoint = ENDPOINT
        profile.httpProfile.reqTimeout = 12
        client = tms_client.TmsClient(
            Credential(secret_id, secret_key, token or None), config.region, profile
        )
        request = models.TextModerationRequest()
        request.Content = base64.b64encode(text.strip().encode("utf-8")).decode("ascii")
        if config.policy:
            request.BizType = config.policy
        start = time.monotonic()
        response = client.TextModeration(request)
        return _result(response, time.monotonic() - start, config.region)
    except TencentCloudSDKException as exc:
        # SDK error messages can contain signed headers, input text or account attributes.
        code = _safe_code(exc.get_code())
        request_id = _safe_code(exc.get_request_id())
        message = ERRORS.get(code.split(".")[0], "请求未完成，请检查网络和腾讯云服务状态。")
        suffix = " · ".join(
            x
            for x in (code, request_id)
            if x and not any(v and v in x for v in (secret_id, secret_key, token))
        )
        raise CloudError(message + (" " + suffix if suffix else "")) from None
    except CloudError:
        raise
    except Exception:
        raise CloudError("腾讯云接口暂时不可用，请稍后手动重试。") from None


class Tencent:
    """Limit the local comparison UI to a single in-flight cloud request."""

    def __init__(self):
        self.config = Settings.load()
        self.guard = Lock()

    def check(self, text: str) -> dict:
        if not self.guard.acquire(blocking=False):
            raise TimeoutError("已有一条腾讯云请求正在处理。")
        try:
            import sqlite3

            from yujing.benchmark.cloud import LEDGER, BudgetError, reserve_interactive

            parse(text)
            if not self.config.available():
                raise CloudError("请先配置腾讯云凭据和 SDK。")
            try:
                reserve_interactive(LEDGER)
            except BudgetError as exc:
                raise CloudError(str(exc)) from None
            except (sqlite3.Error, OSError, ValueError):
                raise CloudError("无法核对本轮调用预算，未向云端发送。") from None
            return moderate(text, self.config)
        finally:
            self.guard.release()


def probe() -> int:
    result = Tencent().check(PROBE)
    print(f"腾讯云 · {result['region']} · {result['suggestion']} / {result['label']}")
    print(
        f"分数 {result['score']} · 耗时 {result['elapsed_ms']} ms · 请求 ID {result['request_id']}"
    )
    return 0
