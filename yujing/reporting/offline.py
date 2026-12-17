"""Build an offline copy of the score and replay tabs using small data chunks."""

import base64
import json
from contextlib import closing

from yujing.datasets.build_index import export_pages
from yujing.datasets.schema import SHARE
from yujing.evaluation.triage_report import snapshot as grade_snapshot
from yujing.files import loads
from yujing.paths import OUT, ROOT
from yujing.web.catalog import connect


def build():
    """Produce a file:// snapshot from the approved index and the optional web bundle."""
    public = ROOT / "static"
    bundle = ROOT / ".cache" / "offline"
    css, script = bundle / "app.css", bundle / "js/main.js"
    if not css.is_file() or not script.is_file():
        raise RuntimeError("请先在仓库根目录运行 pnpm install 和 pnpm bundle。")
    metrics = loads(OUT / "view/metrics.json")
    with closing(connect(SHARE)) as db:
        meta, index = export_pages(db)
    snapshot = json.dumps(
        {
            "metrics": metrics,
            "competition": loads(OUT / "view/competition.json"),
            "grades": grade_snapshot(),
            "examples": index,
            "catalog": meta,
            "independent": loads(OUT / "view/independent.json"),
            "cpu": loads(OUT / "view/deployment.json"),
        },
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).replace("<", "\\u003c")
    icon = base64.b64encode((public / "brand.svg").read_bytes()).decode("ascii")
    html = (public / "index.html").read_text(encoding="utf-8")
    html = html.replace("/brand.svg", "data:image/svg+xml;base64," + icon)
    html = html.replace("__YUJING_MODE__", "report")
    html = html.replace(
        '<link rel="stylesheet" href="/app.css" />',
        "<style>" + css.read_text(encoding="utf-8") + "</style>",
    )
    entry = '<script type="module" src="/js/main.js"></script>'
    if entry not in html or "/app.css" in html:
        raise ValueError("请检查 HTML 入口与打包脚本是否一致。")
    code = script.read_text(encoding="utf-8").replace("</script", "<\\/script")
    html = html.replace(entry, "").replace(
        "</body>", f"<script>window.SNAPSHOT={snapshot};</script><script>{code}</script></body>"
    )
    (OUT / "评测报告.html").write_text(html, encoding="utf-8")
    print("已生成离线网页、数据分页。")


if __name__ == "__main__":
    build()
