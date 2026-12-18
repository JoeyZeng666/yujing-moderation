"""LoRA and pointer-head model. One causal row per question, as in upstream Kev."""

import os

import torch
from peft import get_peft_model_state_dict, set_peft_model_state_dict
from safetensors.torch import load_file
from transformers.utils import logging

from .chat import canonical
from .common import CATS, MODELS
from .vendor.model import (
    SPECIAL,
    DecisionModel,
    encode,
    load_tokenizer,
    rows_of,
    user_tokens,
)

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
logging.set_verbosity_error()
torch.set_num_threads(4)
BASE = MODELS / "kev"


def build(device="cuda"):
    tok = load_tokenizer(str(BASE))
    meta = torch.load(BASE / "head.pt", map_location="cpu", weights_only=True)
    net = DecisionModel(
        str(MODELS / "qwen"),
        tok,
        device,
        lora=meta["lora"],
        head_dim=meta["head_dim"],
        dtype=torch.bfloat16 if device == "cuda" else torch.float32,
    )
    if not net.hybrid:
        raise ValueError("要求使用 Qwen3.5 混合架构底座。")
    net.lm.config.use_cache = False
    data = load_file(BASE / "adapter_model.safetensors")
    loaded = set_peft_model_state_dict(net.lm, data)
    if loaded.unexpected_keys or [k for k in loaded.missing_keys if "lora_" in k]:
        raise ValueError("LoRA 权重与模型不匹配")
    if not len(data) == len(get_peft_model_state_dict(net.lm)) == 372:
        raise ValueError("适配器张量数量不符。")
    net.head.load_state_dict(meta["head"])
    net.head.temperature = meta["temperature"]
    net.eval()
    return tok, net, meta["temperature"]


def trainable(net):
    return {name: p for name, p in net.named_parameters() if p.requires_grad}


def snapshot(net):
    return {
        k: p.detach().to(device="cpu", copy=True).contiguous() for k, p in trainable(net).items()
    }


@torch.no_grad()
def activate(net, data):
    params = trainable(net)
    if params.keys() != data.keys():
        raise ValueError("适配器参数名不一致")
    for name, p in params.items():
        p.copy_(data[name])


SHORT = [
    ("判断末句发言者的" + q + "风险。", ["不相关", "相关但正常", "可疑", "明确违规", "紧急危险"])
    for q in CATS
] + [("末句含义是否明确？", ["明确", "存疑"])]


def state(turns):
    return "\n".join(canonical(turns))


def record(turns):
    return {
        "state": state(turns),
        "questions": [{"instr": q, "options": opts, "label": 0} for q, opts in SHORT],
    }


class Format:
    """Pre-tokenize the fixed question branches. Cross-check against upstream with reference()."""

    def __init__(self, tok):
        self.tok = tok
        self.start = tok.convert_tokens_to_ids(SPECIAL[0])
        e = encode(tok, record(["A：你好"]), strict=True)
        _, _, self.branches = rows_of(e)
        self.limit = 768

    def __call__(self, turns):
        ids = [self.start] + user_tokens(self.tok, state(turns))
        if len(ids) > self.limit:
            raise ValueError("消息编码过长，请减少表情或缩短内容。")
        return [(ids + r["ids"], [len(ids) + j for j in r["opts"]]) for r in self.branches]

    def reference(self, turns):
        return encode(self.tok, record(turns), strict=True, max_state=self.limit)


def flat_logits(net, rows):
    """Right padding cannot affect earlier positions in a causal model.
    Keep the option offsets and read only unpadded positions, including the decision token."""
    maxlen = max(len(row[0]) for row in rows)
    length = ((maxlen + 7) // 8) * 8
    ids = torch.tensor(
        [seq + [net.pad_id] * (length - len(seq)) for seq, op in rows], device=net.device
    )
    indices = torch.tensor(
        [[len(seq) - 1] + op + [0] * (5 - len(op)) for seq, op in rows], device=net.device
    )
    sizes = torch.tensor([len(op) for seq, op in rows], device=net.device)
    h = net.lm(input_ids=ids, use_cache=False).last_hidden_state
    z = h[torch.arange(len(rows), device=net.device)[:, None], indices].float()
    # Read raw scores. Temperature is applied once by probabilities().
    out = (net.head.q(z[:, 0])[:, None, :] * net.head.k(z[:, 1:])).sum(-1) * net.head.scale
    return out.masked_fill(torch.arange(5, device=net.device)[None, :] >= sizes[:, None], -10000.0)


def batches(order, encoded, max_tokens, max_rows):
    block = []
    mx = 0
    for i in order:
        n = len(encoded[i][0])
        if block and (max(mx, n) * (len(block) + 1) > max_tokens or len(block) >= max_rows):
            yield block
            mx = 0
            block = []
        block.append(i)
        mx = max(mx, n)
    if block:
        yield block


@torch.inference_mode()
def logits_for(net, encoded, max_tokens=2816, max_rows=28):
    net.eval()
    order = sorted(range(len(encoded)), key=lambda j: len(encoded[j][0]))
    result = torch.empty((len(encoded), 5), device=net.device)
    for ix in batches(order, encoded, max_tokens, max_rows):
        z = flat_logits(net, [encoded[i] for i in ix])
        result[ix] = z
    return result.cpu().view(-1, 5, 5)


@torch.inference_mode()
def probabilities(net, fmt, temperature, rows, chunk=96):
    import numpy as np

    result = []
    for i in range(0, len(rows), chunk):
        encoded = [v for row in rows[i : i + chunk] for v in fmt(row.turns)]
        try:
            z = logits_for(net, encoded)
        except torch.cuda.OutOfMemoryError:
            torch.cuda.empty_cache()
            z = logits_for(net, encoded, 1000, 10)
        if not torch.isfinite(z).all():
            raise RuntimeError("分值非有限数。")
        result.append((z / temperature).softmax(-1).numpy())
    return np.concatenate(result)
