"""All locations are relative to the checkout. No user-specific paths or network calls."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "yujing"
STATIC = ROOT / "static"
DATA = ROOT / "data"
MODELS = ROOT / "models"
OUT = ROOT / "results"
CACHE_ROOT = ROOT / ".cache"
RESEARCH = CACHE_ROOT / "research"
LOGS = CACHE_ROOT / "runtime"
