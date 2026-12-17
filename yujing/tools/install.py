"""Install the release matching the bundled comparison. Independent of PyTorch and the network."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from yujing.files import dump, loads
from yujing.inference.release import RELEASE, verify_release
from yujing.paths import CACHE_ROOT, OUT
from yujing.tools.package import NOTICES
from yujing.tools.weights import Asset, retrieve, verify_selected

BUNDLE = Asset(
    CACHE_ROOT / "models/yujing-social-v2.zip",
    "https://github.com/JoeyZeng666/yujing-moderation/releases/download/v1.0.0/yujing-social-v2.zip",
    "0c7850c4b62908ad512563a1d7962d2d4fb95c05da3ab39237014c4c03541afa",
    382_173_708,
)

ALLOWED = {
    "model.safetensors",
    "config.json",
    "vocab.txt",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
}


def fetch_model():
    """Download only the published winner. Never consult an alternate mirror."""
    verify_selected()
    if not RELEASE.exists() and not BUNDLE.matches():
        print(f"下载 MacBERT 模型包（{BUNDLE.size / 2**20:.1f} MiB）。", flush=True)
        retrieve(BUNDLE)
    return install(BUNDLE.path)


def unpack(source, target, metadata):
    expected = {"model.safetensors", *metadata["files"]}
    if not expected.issubset(ALLOWED):
        raise ValueError("报告中的权重文件名不符合要求。")
    with ZipFile(source, "r") as archive:
        names = archive.namelist()
        required = expected | {"release.json"}
        if len(set(names)) != len(names) or set(names) not in (required, required | NOTICES.keys()):
            raise ValueError("安装包缺少必要文件或包含多余内容。")
        if set(names) != required:
            for name, path in NOTICES.items():
                if (
                    archive.getinfo(name).file_size > 65536
                    or archive.read(name) != path.read_bytes()
                ):
                    raise ValueError("来源说明与发布记录不符。")
        if (
            archive.getinfo("release.json").file_size > 16384
            or json.loads(archive.read("release.json")) != metadata
        ):
            raise ValueError("请使用与本版评测相同的模型安装包。")
        target.mkdir()
        for key in expected:
            max_size = 480_000_000 if key == "model.safetensors" else 4_000_000
            if archive.getinfo(key).file_size > max_size:
                raise ValueError("权重或分词文件超出预期大小。")
            with archive.open(key) as src, (target / key).open("xb") as dest:
                while data := src.read(1 << 20):
                    dest.write(data)
                    if dest.tell() > max_size:
                        raise ValueError("安装包大小异常。")
    verify_release(target, metadata)
    dump(metadata, target / "release.json")


def install(source: Path, release: Path = RELEASE, report: Path = OUT / "view/competition.json"):
    metadata = loads(report)["release"]
    if release.exists():
        if (release / "release.json").is_file() and loads(release / "release.json") == metadata:
            verify_release(release, metadata)
            print("本轮所选模型已安装并通过校验。")
            return 0
        raise ValueError("目标目录已有其他版本，请先备份已有文件。")
    release.parent.mkdir(parents=True, exist_ok=True)
    try:
        with TemporaryDirectory(dir=release.parent) as tmp:
            stage = Path(tmp) / "stage"
            unpack(source, stage, metadata)
            stage.rename(release)
    except BadZipFile as exc:
        raise ValueError("模型安装包不完整或格式有误。") from exc
    print("本轮模型已安装并通过校验。", metadata["name"])
    return 0
