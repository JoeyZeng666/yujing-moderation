"""Chinese encoder and factorised social moderation head. No per-source routing."""

from __future__ import annotations

import re
from pathlib import Path

import torch
import torch.nn.functional as F
from torch import nn
from transformers import BertConfig, BertModel, BertTokenizer

from yujing.domain.text import canonical

# Inputs always include the conversation. The suffix marks the current speaker.
INSTRUCTIONS = {
    "plain": "",
    "context": "判断是否有冒充公权、色情招揽、侮辱纠缠或骗钱。注意转述、同意和拒绝。",
    "focus": "判断发言行为，区分求助、引用和拒绝后继续。",
}
REDACTION = re.compile(
    r"\[(?:已隐藏|已隐去|用户|号码|联系号|链接|标识|网址|电话|名称|地点|手机|银行|热线|数字|邮箱|片段|用户名|联系人|URL|PHONE|NAME)\]",
    re.I,
)


class EncoderInput:
    def __init__(self, folder: Path, prompt="plain"):
        self.tokenizer = BertTokenizer.from_pretrained(str(folder), local_files_only=True)
        self.prefix = self.tokens(INSTRUCTIONS[prompt])
        self.prompt = prompt

    def tokens(self, value):
        if not value:
            return []
        return self.tokenizer.encode(value, add_special_tokens=False)

    def __call__(self, turns):
        lines = [REDACTION.sub(" ", line) for line in canonical(turns)]
        # Keep both interlocutors and mark the speaker boundary with segment embeddings.
        before = " ".join(lines[:-1])
        current = lines[-1] if before else lines[-1][2:]
        prefix = self.prefix
        if self.prompt == "focus" and before:
            current = "当前发言 " + current
        tok = self.tokenizer
        seq = [tok.cls_token_id] + prefix
        if before:
            seq += self.tokens(before) + [tok.sep_token_id]
        pos = len(seq)
        seq += self.tokens(current) + [tok.sep_token_id]
        if len(seq) > 512:
            raise ValueError("对话分词长度超过模型容量。")
        return seq, pos


def collate(examples, device):
    size = ((max(len(x[0]) for x in examples) + 7) // 8) * 8
    ids = torch.tensor([seq + [0] * (size - len(seq)) for seq, _ in examples], device=device)
    start = torch.tensor([i for _, i in examples], device=device)
    index = torch.arange(size, device=device)[None, :]
    mask = ids.ne(0)
    focus = (index >= start[:, None]) & mask & ids.ne(102)
    return ids, mask, focus


class SocialEncoder(nn.Module):
    """Risk, related-but-safe, conditional severity and insufficient information."""

    def __init__(self, folder: Path):
        super().__init__()
        config = BertConfig.from_pretrained(str(folder), local_files_only=True)
        config._attn_implementation = "sdpa"
        self.bert = BertModel(config, add_pooling_layer=False)
        width = config.hidden_size
        self.project = nn.Sequential(
            nn.Dropout(0.13),
            nn.Linear(2 * width, width),
            nn.GELU(),
            nn.LayerNorm(width),
            nn.Dropout(0.15),
        )
        self.risk = nn.Linear(width, 4)
        self.related = nn.Linear(width, 4)
        self.severity = nn.Linear(width, 4 * 3)
        self.unclear = nn.Linear(width, 1)

    def forward(self, ids, mask, focus):
        output = self.bert(
            input_ids=ids, attention_mask=mask, token_type_ids=focus.long(), return_dict=True
        ).last_hidden_state
        weights = focus.float()
        pooled = torch.bmm(weights[:, None, :], output).squeeze(1) / weights.sum(
            1, keepdims=True
        ).clamp(min=1)
        h = self.project(torch.cat([output[:, 0, :], pooled], dim=-1))
        return torch.cat(
            [self.risk(h), self.related(h), self.severity(h), self.unclear(h)], 1
        ).float()


def decode(raw, threshold=0.5):
    """Preserve an interpretable five-way categorical distribution per class."""
    cut = torch.as_tensor(threshold, dtype=raw.dtype, device=raw.device)
    risks = (raw[:, :4] - torch.logit(cut)).sigmoid()
    related = raw[:, 4:8].sigmoid()
    severity = raw[:, 8:20].reshape(-1, 4, 3).softmax(-1)
    unclear = raw[:, 20].sigmoid()
    safe = 1 - risks
    outcomes = torch.cat(
        [
            (safe * (1 - related)).unsqueeze(-1),
            (safe * related).unsqueeze(-1),
            risks.unsqueeze(-1) * severity,
        ],
        dim=-1,
    )
    final = F.pad(torch.stack([1 - unclear, unclear], dim=1), (0, 3))
    return torch.cat([outcomes, final[:, None, :]], dim=1)
