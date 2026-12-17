"""Stop only servers for which this checkout owns a local control key."""

from __future__ import annotations

import json
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

from yujing.paths import LOGS


def inspect_server(port: int) -> dict:
    try:
        with build_opener(ProxyHandler({})).open(
            f"http://127.0.0.1:{port}/api/status", timeout=1
        ) as response:
            data = json.loads(response.read(4096))
            return data if isinstance(data, dict) else {}
    except (URLError, OSError, ValueError):
        return {}


def stop(port: int) -> bool:
    from yujing.web.server import APP

    path = LOGS / f"local-{port}.key"
    if not path.is_file() or inspect_server(port).get("app") != APP:
        return False
    request = Request(
        f"http://127.0.0.1:{port}/internal/quit",
        data=b"",
        headers={"X-Local-Stop": path.read_text(encoding="ascii")},
    )
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=3) as response:
            return response.status == 200
    except (URLError, OSError):
        return False
