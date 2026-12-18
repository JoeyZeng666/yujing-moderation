"""Fetch pinned upstream files and the sole released adapter, checking every digest."""

import argparse
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

from kev.common import (
    MODELS,
    ROOT,
    WEIGHTS,
    read_json,
    sha256,
    verify_manifest,
    verify_models,
)

ADAPTER = (
    "https://github.com/JoeyZeng666/yujing-moderation/releases/download/v2.0.0/kev-chat.safetensors"
)


def assets():
    release = verify_manifest()
    yield WEIGHTS, ADAPTER, release["sha256"], 45_442_256
    for name, url, digest, size in read_json(MODELS / "sources.json"):
        target = ROOT / name.replace("\\", "/")
        if target.parent not in (MODELS / "kev", MODELS / "qwen") or not url.startswith(
            "https://huggingface.co/"
        ):
            raise ValueError(f"Unexpected upstream path {name}")
        yield target, url, digest, size


def download(url: str, pending: Path, size: int):
    """Resume a partial file only when the server confirms its byte offset."""
    for attempt in range(3):
        start = pending.stat().st_size if pending.exists() else 0
        if start == size:
            return
        headers = {"User-Agent": "yujing-moderation/2.0", "Accept-Encoding": "identity"}
        if 0 < start < size:
            headers["Range"] = f"bytes={start}-"
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=120) as response:
                if response.status == 206 and not response.headers.get(
                    "Content-Range", ""
                ).startswith(f"bytes {start}-"):
                    raise ValueError("服务器返回的下载偏移不一致。")
                with pending.open("ab" if response.status == 206 else "wb") as out:
                    shutil.copyfileobj(response, out, 1024 * 1024)
            if pending.stat().st_size == size:
                return
            raise OSError("文件没有完整下载。")
        except (OSError, urllib.error.URLError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def ensure(target, url, digest, size):
    label = target.relative_to(ROOT).as_posix()
    if target.is_file():
        if target.stat().st_size == size and sha256(target) == digest:
            print("OK", label)
            return
        raise ValueError(f"现有文件校验失败，已保留原文件。请检查 {label}")
    target.parent.mkdir(exist_ok=True, parents=True)
    temporary = target.with_name(target.name + ".part")
    print(f"下载 {label}  {size / 2**20:.2f} MiB", flush=True)
    download(url, temporary, size)
    if sha256(temporary) != digest:
        temporary.unlink()
        raise ValueError(f"下载的文件 SHA-256 不匹配 {label}")
    temporary.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只核对本地文件，不下载")
    args = parser.parse_args()
    if not args.check:
        for item in assets():
            ensure(*item)
    verify_models()
    print("Kev、Qwen 与第 4 轮微调文件校验通过。")


if __name__ == "__main__":
    main()
