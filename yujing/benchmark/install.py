"""Stage the locked model privately. The distributable report contains no learned weights."""

from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from yujing.benchmark.dataset import HOME
from yujing.benchmark.encoder_files import BASE, HASHES
from yujing.files import digest, dump
from yujing.inference.release import RELEASE, active, verify_release
from yujing.paths import MODELS


def manifest(winner: dict, lock: str) -> dict:
    config = {k: winner[k] for k in ("name", "family", "prompt", "sha256", "threshold", "epoch")}
    config["lock"] = lock
    config["files"] = (
        {k: v for k, v in HASHES.items() if k != "pytorch_model.bin"}
        if winner["family"] == "macbert"
        else {}
    )
    return config


def install():
    from yujing.benchmark.choose import LOCK, verify_lock

    winner = verify_lock()["selected"]
    info = manifest(winner, digest(LOCK))
    if RELEASE.exists():
        if active() != info:
            raise ValueError("已有不同的本机模型，未覆盖。")
        verify_release(RELEASE, info)
        return info
    MODELS.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=MODELS) as tmp:
        stage = Path(tmp) / "verified"
        stage.mkdir()
        copyfile(HOME / info["name"] / "model.safetensors", stage / "model.safetensors")
        for file in info["files"]:
            copyfile(BASE / file, stage / file)
        verify_release(stage, info)
        dump(info, stage / "release.json")
        stage.rename(RELEASE)
    return info


def bundle(info, destination: Path):
    verify_release(RELEASE, info)
    with ZipFile(destination, "x", compression=ZIP_DEFLATED, compresslevel=1) as archive:
        for file in ("model.safetensors", *info["files"], "release.json"):
            archive.write(RELEASE / file, arcname=file)


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser()
    cli.add_argument("--bundle", type=Path)
    args = cli.parse_args()
    metadata = install()
    if args.bundle:
        bundle(metadata, args.bundle)
        print("安装包指纹", digest(args.bundle))
    print("已安装", metadata["name"], metadata["sha256"])
