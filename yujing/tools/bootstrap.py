"""Set up an isolated live demo. The report command never invokes this module."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import venv
from pathlib import Path

from yujing.paths import ROOT


def interpreter(venv_dir: Path) -> Path:
    return venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def lock_key(backend: str) -> str:
    digest = hashlib.sha256()
    digest.update((ROOT / "requirements.txt").read_bytes())
    for name in ("runtime", "tencent", backend):
        digest.update((ROOT / "requirements" / f"{name}.txt").read_bytes())
    return digest.hexdigest()


def ensure_environment(backend: str) -> Path:
    if backend not in ("cpu", "cuda"):
        raise ValueError("请选择 cpu 或 cuda。")
    if sys.version_info[:2] not in ((3, 11), (3, 12), (3, 13)):
        raise RuntimeError("实时推理依赖支持 Python 3.11 至 3.13。可用 Python 3.12 重试。")
    if sys.platform == "darwin" and backend == "cuda":
        raise RuntimeError("macOS 请使用 CPU 模式。")
    directory = ROOT / f".venv-{backend}"
    executable = interpreter(directory)
    signature = directory / ".yujing-dependencies"
    if not executable.is_file():
        print("创建独立环境", directory.name, flush=True)
        venv.create(directory, with_pip=True)
    key = lock_key(backend)
    if not signature.is_file() or signature.read_text(encoding="ascii").strip() != key:
        print("安装实时推理依赖。首次使用需要联网。", flush=True)
        subprocess.run(
            [
                str(executable),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-r",
                str(ROOT / "requirements" / f"{backend}.txt"),
            ],
            cwd=ROOT,
            check=True,
        )
        signature.write_text(key, encoding="ascii")
    return executable


def demo(backend: str, port: int, open_browser: bool) -> int:
    from yujing.tools.install import fetch_model
    from yujing.tools.weights import fetch

    executable = ensure_environment(backend)
    fetch_model()
    fetch()
    args = [
        str(executable),
        "-X",
        "utf8",
        "-m",
        "yujing",
        "serve",
        "--device",
        backend,
        "--port",
        str(port),
    ]
    if open_browser:
        args.append("--open")
    return subprocess.call(args, cwd=ROOT)
