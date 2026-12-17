"""Pinned, resumable Hugging Face downloads. No model imports or implicit network use."""

from __future__ import annotations

import re
import shutil
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from yujing.files import digest, loads
from yujing.paths import MODELS, OUT, ROOT

MANIFEST = MODELS / "sources.json"
REPOSITORIES = {"qwen": "Qwen/Qwen3.5-0.8B-Base", "kev": "jaredpalmer/kev-0.8b"}


@dataclass(frozen=True)
class Asset:
    path: Path
    url: str
    sha256: str
    size: int

    def matches(self, check_digest: bool = True) -> bool:
        return (
            self.path.is_file()
            and self.path.stat().st_size == self.size
            and (not check_digest or digest(self.path) == self.sha256)
        )


def assets(manifest: Path = MANIFEST, root: Path = ROOT) -> list[Asset]:
    """Reject off-site URLs or file paths outside the designated model directory."""
    result = []
    seen = set()
    for relative, url, fingerprint, size in loads(manifest):
        parts = PurePosixPath(relative.replace("\\", "/")).parts
        if len(parts) != 3 or parts[0] != "models" or parts[1] not in REPOSITORIES:
            raise ValueError(f"未知模型路径 {relative}")
        _, kind, name = parts
        path = root.joinpath(*parts)
        parsed = urlsplit(url)
        prefix = f"/{REPOSITORIES[kind]}/resolve/"
        if (
            parsed.scheme != "https"
            or parsed.netloc != "huggingface.co"
            or not parsed.path.startswith(prefix)
            or parsed.query
            or parsed.fragment
            or not re.fullmatch(r"[0-9a-f]{40}/" + re.escape(name), parsed.path[len(prefix) :])
            or not re.fullmatch(r"[a-zA-Z0-9_.-]+", name)
            or name in (".", "..")
            or not path.resolve().is_relative_to((root / "models").resolve())
            or path in seen
            or not re.fullmatch("[a-f0-9]{64}", fingerprint)
            or size <= 0
        ):
            raise ValueError(f"模型清单不合法 {relative}")
        seen.add(path)
        result.append(Asset(path, url, fingerprint, size))
    if not result:
        raise ValueError("模型清单为空。")
    return result


def verify_selected() -> None:
    """Check the release against the frozen choice, even on a report-only checkout."""
    lock = OUT / "view/selection.lock.json"
    expected = loads(OUT / "view/competition.json")["release"]
    winner = loads(lock)["selected"]
    fields = ("name", "family", "epoch", "sha256", "threshold", "prompt")
    if digest(lock) != expected["lock"] or any(winner[k] != expected[k] for k in fields):
        raise RuntimeError("报告与选模记录不符，请从同一版本恢复文件。")


def transfer(asset: Asset, temporary: Path, opener: Callable = urlopen) -> None:
    """Continue a partial transfer only when the response starts at the requested offset."""
    offset = temporary.stat().st_size if temporary.exists() else 0
    if offset > asset.size:
        offset = 0
    if offset != asset.size:
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        with opener(Request(asset.url, headers=headers), timeout=90) as response:
            if response.status == 200:
                offset = 0
            elif response.status != 206 or not response.headers.get("Content-Range", "").startswith(
                f"bytes {offset}-"
            ):
                raise OSError("下载服务器返回的分段与请求不符。")
            with temporary.open("ab" if offset else "wb") as stream:
                while block := response.read(1024 * 1024):
                    if stream.tell() + len(block) > asset.size:
                        raise ValueError(f"上游数据超过预期大小 {asset.path.name}")
                    stream.write(block)
    if temporary.stat().st_size != asset.size:
        raise OSError("下载尚未完成。")
    if digest(temporary) != asset.sha256:
        temporary.unlink()
        raise ValueError(f"SHA-256 不匹配，未替换 {asset.path.name}。")
    temporary.replace(asset.path)


def retrieve(asset: Asset) -> None:
    asset.path.parent.mkdir(parents=True, exist_ok=True)
    partial = asset.path.with_name(asset.path.name + ".part")
    for attempt in range(4):
        try:
            transfer(asset, partial)
            print("已校验", asset.path.name, flush=True)
            return
        except OSError as exc:
            if attempt == 3:
                raise RuntimeError(f"未能下载 {asset.path.name}，再次执行可续传。") from exc
            time.sleep(2**attempt)


def fetch(*, dry_run: bool = False, verify_only: bool = False) -> int:
    verify_selected()
    missing = [asset for asset in assets() if not asset.matches(check_digest=not dry_run)]
    if not missing:
        print("模型文件已齐备。" if dry_run else "模型文件 SHA-256 校验通过。")
        return 0
    required = sum(asset.size for asset in missing)
    print(f"待准备 {len(missing)} 个上游文件，共 {required / 1e9:.2f} GB。", flush=True)
    if dry_run or verify_only:
        return int(verify_only)
    if shutil.disk_usage(MODELS).free < required:
        raise RuntimeError("磁盘可用空间不足。")
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(retrieve, missing))
    return 0
