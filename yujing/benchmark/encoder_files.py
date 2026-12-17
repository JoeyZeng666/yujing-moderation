"""Pinned Chinese MacBERT base mirror. Never import external model code."""

from pathlib import Path
from urllib.request import urlopen

from yujing.files import digest
from yujing.paths import MODELS

BASE = MODELS / "macbert-base"
REV = "a986e004d2a7f2a1c2f5a3edef4e20604a974ed1"
REPO = "hfl/chinese-macbert-base"
HASHES = {
    "config.json": "648c8a2b51c12551f94bae19a66c21a59c9bd8aa0ebb99f2a0af7236cdb99daa",
    "tokenizer.json": "53ff61207898738bbdc000f38abebef01041c8d23b6270c11855fc692d0a3ad6",
    "vocab.txt": "45bbac6b341c319adc98a532532882e91a9cefc0329aa57bac9ae761c27b291c",
    "tokenizer_config.json": "61785aeaba176fba6d6489f27dccfd2ddee6aee2af0e590451cab7d8b57e0874",
    "special_tokens_map.json": "303df45a03609e4ead04bc3dc1536d0ab19b5358db685b6f3da123d05ec200e3",
    "pytorch_model.bin": "db0506d985574b80c33eec1cf13bd4c130585568753175871095ca13dbad9e23",
}


def obtain(name: str, directory: Path = BASE):
    sha = HASHES[name]
    path = directory / name
    if path.exists():
        if digest(path) != sha:
            raise ValueError(f"权重文件的 SHA-256 校验失败 {name}")
        return
    directory.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".partial")
    for source in (
        f"https://www.modelscope.cn/models/{REPO}/resolve/master/{name}",
        f"https://huggingface.co/{REPO}/resolve/{REV}/{name}",
    ):
        try:
            with urlopen(source, timeout=45) as response, tmp.open("wb") as out:
                while chunk := response.read(1 << 20):
                    out.write(chunk)
                    if out.tell() > 412_000_000:
                        raise ValueError("超出预期大小。")
            if digest(tmp) == sha:
                tmp.replace(path)
                print(name, path.stat().st_size, "verified", flush=True)
                return
        except (OSError, ValueError) as error:
            print(name, type(error).__name__, flush=True)
        finally:
            tmp.unlink(missing_ok=True)
    raise RuntimeError(f"无法下载或校验 {name}")


if __name__ == "__main__":
    for file in HASHES:
        obtain(file)
