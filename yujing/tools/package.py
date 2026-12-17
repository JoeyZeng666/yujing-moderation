"""Build the public release from the verified model, without filesystem metadata."""

from __future__ import annotations

import argparse
from pathlib import Path
from shutil import copyfileobj
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from yujing.files import digest, loads
from yujing.inference.release import RELEASE, verify_release
from yujing.paths import MODELS, OUT, ROOT

NOTICES = {
    "NOTICE.md": MODELS / "NOTICE.md",
    "LICENSE-APACHE-2.0.txt": ROOT / "upstream/LICENSE",
    "LICENSE-COLD.txt": ROOT / "upstream/COLD_LICENSE",
    "LICENSE-SWSR.txt": ROOT / "upstream/SWSR_LICENSE",
}


def build(source, destination):
    info = loads(OUT / "view/competition.json")["release"]
    if loads(source / "release.json") != info:
        raise ValueError("模型版本与报告不符。")
    verify_release(source, info)
    files = {name: source / name for name in ("model.safetensors", *info["files"], "release.json")}
    with ZipFile(destination, "x") as archive:
        for name, path in {**files, **NOTICES}.items():
            header = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            header.create_system = 3
            header.external_attr = 0o100644 << 16
            header.compress_type = ZIP_DEFLATED
            with path.open("rb") as src, archive.open(header, "w") as dst:
                copyfileobj(src, dst, 1024**2)
    return digest(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--source", type=Path, default=RELEASE)
    args = parser.parse_args()
    print(build(args.source, args.destination), args.destination.stat().st_size)
