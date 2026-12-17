"""Verify public source snapshots. Fetch data files only, never run upstream code."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from yujing.datasets.schema import SHARE, check_reference, connect_readonly
from yujing.files import digest
from yujing.paths import RESEARCH

BASE = RESEARCH / "second"
ALLOWED = {"www.kaggle.com", "raw.githubusercontent.com", "huggingface.co"}


def obtain(source: dict, download: bool) -> Path:
    name = source["file"]
    path = (RESEARCH / name).resolve()
    url = source["source"]
    uri = urlsplit(url)
    if (
        not path.is_relative_to(RESEARCH.resolve())
        or uri.scheme != "https"
        or uri.netloc not in ALLOWED
    ):
        raise ValueError(f"数据路径或来源无效 {name}")
    if path.is_file():
        if digest(path) != source["sha256"]:
            raise ValueError(f"原始数据与冻结指纹不符，保留原文件 {name}")
        return path
    if not download:
        raise FileNotFoundError(f"缺少 {name}，可用 python -m yujing restore-data 准备公开资料。")
    path.parent.mkdir(parents=True, exist_ok=True)
    request = Request(
        url,
        headers={
            "User-Agent": "kaggle-api-v1.7.4"
            if uri.netloc == "www.kaggle.com"
            else "YujingResearch/1.0"
        },
    )
    with NamedTemporaryFile(dir=path.parent, delete=False, suffix=".partial") as tmp:
        temporary = Path(tmp.name)
    try:
        with urlopen(request, timeout=90) as response, temporary.open("wb") as out:
            while chunk := response.read(1 << 20):
                if out.tell() + len(chunk) > source["size"]:
                    raise ValueError(f"来源文件超出记录长度 {name}")
                out.write(chunk)
        if temporary.stat().st_size != source["size"] or digest(temporary) != source["sha256"]:
            raise ValueError(f"未导入版本不同的来源 {name}。请检查上游版本或授权。")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


def verify(*, download: bool = False):
    check_reference()
    with closing(connect_readonly(SHARE)) as db:
        items = [
            {"file": k, "source": url, "sha256": sha, "size": n}
            for k, url, sha, n in db.execute("SELECT file,url,digest,bytes FROM upstream")
        ]
    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(lambda source: obtain(source, download), items))
    print(f"已核对 {len(items)} 个公开来源文件的 SHA-256。")
