"""Ordered labels, stable across input preparation, evaluation and serving."""

CATS = ("涉政", "色情", "骚扰", "诈骗")
GRADES = ("NONE", "RELATED", "P2", "P1", "P0")
NAMES = ("无关", "仅相关", "轻微或可疑", "明确风险", "严重且紧迫")
DISPLAY = {
    "P0": "紧急风险",
    "P1": "明确风险",
    "P2": "轻度或疑似风险",
    "NONE": "未见风险",
    "UNKNOWN": "信息不足",
}
MAX_TURNS, MAX_CHARS = 14, 360
