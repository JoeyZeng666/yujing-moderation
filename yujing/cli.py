"""Command-line entry point. The default path uses only the Python standard library."""

from __future__ import annotations

import argparse
import os
import platform
import sqlite3
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from yujing.datasets.schema import SHARE, check_reference, connect_readonly, workbook_path
from yujing.paths import OUT, STATIC

REPORT_PORT = 8767
LIVE_PORT = 8766


def port_number(value: str) -> int:
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("端口应介于 1 和 65535 之间。")
    return port


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        prog="python -m yujing", description="语境 · 中文社交对话审核实验。默认打开只读报告。"
    )
    cli.add_argument("--open", action="store_true", help="用默认浏览器打开页面")
    cli.add_argument("--port", type=port_number, default=REPORT_PORT, help="默认报告端口 8767")
    commands = cli.add_subparsers(dest="command", metavar="命令")
    for name, desc in [
        ("report", "浏览报告和数据集，不下载模型"),
        ("demo", "安装独立环境、校验模型并启动实时演示"),
        ("serve", "用已有环境和本地模型启动实时演示"),
    ]:
        item = commands.add_parser(name, help=desc, description=desc)
        item.add_argument(
            "--port", default=REPORT_PORT if name == "report" else LIVE_PORT, type=port_number
        )
        item.add_argument(
            "--open", action="store_true", default=argparse.SUPPRESS, help="自动打开浏览器"
        )
        if name != "report":
            choices = ("cpu", "cuda")
            item.add_argument(
                "--device",
                choices=choices,
                default="cpu",
                help="默认 cpu",
            )
    data = commands.add_parser("data", help="从唯一的 .xlsx 工作簿校验样本并同步分页索引")
    action = data.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="只检查，不替换现有索引")
    action.add_argument("--open", action="store_true", help="用系统默认程序打开当前工作簿")
    restore = commands.add_parser(
        "restore-data", help="从公开来源校验并恢复脱敏数据，仅用于本机查阅"
    )
    restore.add_argument("--cached-only", action="store_true", help="只用本机缓存，禁止联网")
    commands.add_parser("tencent", help="向腾讯云提交一条固定的无个人信息短句，产生一次 API 调用")
    commands.add_parser("model", help="下载并校验本轮 MacBERT 模型，跳过基线模型")
    weights = commands.add_parser("install", help="离线校验并安装与本轮报告对应的模型压缩包")
    weights.add_argument("bundle", type=Path)
    get = commands.add_parser("fetch", help="只准备已固定版本的上游权重")
    get.add_argument("--dry-run", action="store_true", help="只估算所需下载量")
    commands.add_parser("audit", help="离线核对分区，并从逐条记录重算公开报告")
    health = commands.add_parser("doctor", help="离线检查运行环境和文件")
    health.add_argument("--verify", action="store_true", help="额外检查全部上游权重的 SHA-256")
    stop = commands.add_parser("stop", help="停止本目录启动的演示服务")
    stop.add_argument("--port", type=port_number, help="仅停止指定端口")
    return cli


def check_report() -> None:
    required = [
        SHARE,
        OUT / "view/metrics.json",
        OUT / "view/competition.json",
        SHARE.with_name("observations.sqlite3"),
        OUT / "view/independent.json",
        OUT / "view/deployment.json",
        STATIC / "index.html",
        STATIC / "js/main.js",
    ]
    missing = [p.name for p in required if not p.is_file()]
    if missing:
        raise RuntimeError("报告文件缺失，请检查克隆是否完整。" + "、".join(missing))


def doctor(verify: bool) -> int:
    from contextlib import closing

    from yujing.evaluation.verify import verify_splits
    from yujing.tencent import Settings
    from yujing.tools.weights import assets, fetch, verify_selected
    from yujing.web.catalog import query

    check_report()
    metadata = query("/api/catalog/meta", database=SHARE)
    if metadata["source"] != "share":
        raise RuntimeError("公开索引指向错误的数据源。")
    print(f"Python {platform.python_version()} · SQLite {sqlite3.sqlite_version}")
    print(f"报告可用，共 {sum(metadata['stats'].values()):,} 行，每页 {metadata['size']} 行。")
    check_reference()
    with closing(connect_readonly(SHARE)) as db:
        counts = verify_splits(db)
    if workbook_path().is_file():
        print(
            f"本机 Excel 已配置。可用 python -m yujing data --check 核对 {workbook_path().name}。"
        )
    else:
        print("未找到本机 Excel，可浏览公开索引。")
    print("腾讯云配置已就绪，未发请求。" if Settings.load().available() else "腾讯云未配置，可选。")
    print(f"新分区清单通过校验，测试 {counts['holdout']:,} 条、候选验证 {counts['nextdev']:,} 条。")
    verify_selected()
    from yujing.inference.release import RELEASE, active, display_name, verify_release

    if info := active():
        verify_release(RELEASE, info)
        print("当前模型已校验", display_name(info["family"]), info["name"])
    else:
        print("报告可直接浏览。用 python -m yujing model 安装选定的模型。")
    if verify:
        return fetch(verify_only=True)
    pending = sum(a.size for a in assets() if not a.matches(check_digest=False))
    if pending:
        print(
            f"双模型对照页面另需约 {pending / 1e9:.2f} GB 上游文件，可用 python -m yujing demo 准备。"
        )
    else:
        print("上游权重文件已就位，执行 doctor --verify 可复核内容。")
    return 0


def dispatch(args: argparse.Namespace) -> int:
    match args.command:
        case "data":
            from yujing.datasets.workbook import sync

            path = workbook_path()
            if not path.is_file() or path.suffix.lower() != ".xlsx":
                raise ValueError(
                    "请检查 local.toml 的 Excel 路径，或放入 data/社交审核数据集.xlsx。"
                )
            if args.open:
                if os.name == "nt":
                    os.startfile(path)
                else:
                    subprocess.run(
                        ["open" if sys.platform == "darwin" else "xdg-open", str(path)], check=True
                    )
                return 0
            print("正在读取本机工作簿", path)
            status = sync(check=args.check)
            print(
                "只读检查通过" if args.check else "同步成功",
                f"共 {status['rows']:,} 行，已复核 {sum(status['reviewed'].values()):,} 行。",
            )
            return 0
        case "restore-data":
            from yujing.curation.restore import restore

            restore(download=not args.cached_only)
            return 0
        case "audit":
            from yujing.evaluation.verify import report

            return report()
        case "doctor":
            return doctor(args.verify)
        case "tencent":
            from yujing.tencent import probe

            return probe()
        case "model":
            from yujing.tools.install import fetch_model

            return fetch_model()
        case "install":
            from yujing.tools.install import install

            return install(args.bundle)
        case "fetch":
            from yujing.tools.weights import fetch

            return fetch(dry_run=args.dry_run)
        case "stop":
            from yujing.web.stop import stop

            for port in [args.port] if args.port else [REPORT_PORT, LIVE_PORT, 8777]:
                if stop(port):
                    print("已停止", port)
            return 0
        case "demo":
            from yujing.tools.bootstrap import demo

            check_report()
            return demo(args.device, args.port, args.open)
        case "serve":
            from importlib.util import find_spec

            from yujing.tools.weights import assets, verify_selected
            from yujing.web.server import serve

            check_report()
            verify_selected()
            from yujing.inference.release import active

            if not active():
                raise RuntimeError("请先运行 python -m yujing model 或 python -m yujing demo。")
            if not all(a.matches(check_digest=False) for a in assets()):
                raise RuntimeError("上游权重不完整，请使用 python -m yujing fetch 或 demo。")
            if find_spec("torch") is None:
                raise RuntimeError(
                    "当前 Python 没有 PyTorch。可用 python -m yujing demo 创建独立环境。"
                )
            return serve(args.device, args.port, args.open)
        case _:
            from yujing.web.server import serve

            check_report()
            return serve("report", args.port, args.open)


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return dispatch(parser().parse_args(argv))
    except (
        OSError,
        RuntimeError,
        sqlite3.Error,
        ValueError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"语境启动失败　{error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
