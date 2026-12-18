"""Lazy, single-copy local inference. The report and dataset pages never load torch."""

from threading import BoundedSemaphore, Lock

from kev.chat import parse
from kev.common import MODELS, WEIGHTS


class Runtime:
    def __init__(self, device):
        self.device = device
        self.predictor = None
        self.lock = Lock()
        self.slots = BoundedSemaphore(4)
        self.state = "idle"

    def load(self):
        with self.lock:
            if self.predictor is None:
                if not WEIGHTS.is_file() or not (MODELS / "qwen/config.json").is_file():
                    raise ValueError(
                        "快速测试需先安装推理依赖，再运行 python script/fetch_models.py。详见 README。"
                    )
                self.state = "loading"
                try:
                    from kev.predict import Predictor

                    self.predictor = Predictor(self.device)
                    self.device = self.predictor.device
                    self.state = "ready"
                except ImportError as exc:
                    self.state = "error"
                    raise ValueError(
                        "请先运行 python -m pip install -r script/requirements.txt 并重新启动。"
                    ) from exc
                except Exception:
                    self.state = "error"
                    raise
            return self.predictor

    def compare(self, text):
        turns = parse(text)
        if not self.slots.acquire(blocking=False):
            raise BlockingIOError("当前请求较多，请稍后再试。")
        try:
            return self.load().compare(turns)
        finally:
            self.slots.release()
