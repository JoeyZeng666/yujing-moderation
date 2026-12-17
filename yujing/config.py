"""Local file locations. Never store API keys or chat content in configuration."""

from __future__ import annotations

import tomllib
from pathlib import Path

from yujing.paths import ROOT


def settings(section: str) -> dict[str, str]:
    local = ROOT / "local.toml"
    if not local.exists():
        return {}
    try:
        config = tomllib.loads(local.read_text(encoding="utf-8-sig")).get(section, {})
    except tomllib.TOMLDecodeError:
        raise ValueError("请检查 local.toml 的格式。") from None
    if not isinstance(config, dict) or not all(isinstance(v, str) for v in config.values()):
        raise ValueError(f"请检查 local.toml 的 [{section}] 配置。")
    return config


def local_path(value: str) -> Path:
    return (ROOT / Path(value).expanduser()).resolve()
