"""Compare original Kev against the one locally installed validation winner."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from threading import Lock
from typing import Protocol

from yujing.inference.release import SelectedPair, active, display_name

Turns = list[str]
Decision = dict


@dataclass(frozen=True)
class ModelInfo:
    name: str
    device: str


class Predictor(Protocol):
    info: ModelInfo

    def predict(self, stage: str, turns: Turns) -> Decision: ...


class LocalPredictor:
    """Keep just the original parameters and the one selected on the validation set."""

    def __init__(self, device: str):
        import torch

        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("未检测到可用的 CUDA 设备，请选择 CPU 模式。")
        self.release = active()
        if not self.release:
            raise RuntimeError("请先用 python -m yujing model 安装选定的模型。")
        self.model = SelectedPair(device, self.release)
        self.info = ModelInfo(display_name(self.release["family"]), device.upper())

    def predict(self, stage: str, turns: Turns) -> Decision:
        return self.model.predict(stage, turns)


def create_predictor(backend: str) -> Predictor:
    if backend not in ("cpu", "cuda"):
        raise ValueError(f"未知推理后端 {backend}")
    if backend == "cpu":
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        TOKENIZERS_PARALLELISM="false",
        HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_PROGRESS_BARS="1",
    )
    return LocalPredictor(backend)


class Session:
    """The parameters change in-place, so keep both passes under a single lock."""

    def __init__(self, predictor: Predictor, timeout: float = 4.0):
        self.predictor = predictor
        self.info = predictor.info
        self.timeout = timeout
        self._guard = Lock()

    def compare(self, turns: Turns) -> dict:
        if not self._guard.acquire(timeout=self.timeout):
            raise TimeoutError("模型正忙。")
        try:
            started = time.perf_counter()
            before = self.predictor.predict("before", turns)
            switched = time.perf_counter()
            after = self.predictor.predict("after", turns)
            ended = time.perf_counter()
            return {
                "model": self.info.name,
                "before": before,
                "after": after,
                "before_ms": round((switched - started) * 1000, 1),
                "after_ms": round((ended - switched) * 1000, 1),
                "total_ms": round((ended - started) * 1000, 1),
            }
        finally:
            self._guard.release()
