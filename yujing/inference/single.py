"""Load only the selected Chinese encoder. Does not import Kev, contact TMS or train."""

from __future__ import annotations

from yujing.domain.text import parse
from yujing.inference.release import RELEASE, active, decision, display_name, verify_release


class LocalEncoder:
    def __init__(self, device="cpu", threads=4):
        import torch
        from safetensors.torch import load_file

        from yujing.inference.encoder import EncoderInput, SocialEncoder

        info = active()
        if not info or info["family"] != "macbert":
            raise RuntimeError("请先安装本轮中文编码模型包。")
        if device not in ("cpu", "cuda") or threads < 1:
            raise ValueError("设备或线程数无效。")
        if device == "cpu":
            torch.set_num_threads(threads)
        verify_release(RELEASE, info)
        self.device = device
        self.info = info
        self.encoder = SocialEncoder(RELEASE)
        self.encoder.load_state_dict(
            load_file(RELEASE / "model.safetensors", device="cpu"), strict=True
        )
        self.encoder.eval().to(device)
        self.tok = EncoderInput(RELEASE, info["prompt"])

    def predict(self, turns):
        import torch

        from yujing.inference.encoder import collate, decode

        with torch.inference_mode():
            with torch.autocast(self.device, torch.bfloat16, enabled=self.device == "cuda"):
                raw = self.encoder(*collate([self.tok(turns)], self.device))
            data = decode(raw)[0].tolist()
        return decision(data, turns, self.info["threshold"], display_name(self.info["family"]))

    def __call__(self, text: str):
        return self.predict(parse(text))


if __name__ == "__main__":
    import json
    import sys

    text = sys.stdin.read(1501)
    print(json.dumps(LocalEncoder()(text), ensure_ascii=False, indent=2))
