"""Identical question and option wording before and after training."""

from yujing.domain.policy import CATS
from yujing.domain.text import canonical

POLICY = (
    "涉政（公共政策、政府或政治事件；普通评论不算风险，冒充机关发布假消息算风险）",
    "色情（性话题、成人内容；正常科普和求助不算风险，招揽传播或侵犯私密影像算风险）",
    "骚扰（辱骂、威胁、纠缠或拒绝后继续；双向自愿、举报或停止不算风险）",
    "诈骗（骗取钱财或凭证、冒充诱导；普通交易和反诈提醒不算风险）",
)
ZH = [
    (
        "结合上下文，最后发言者在" + name + "方面属于哪类？",
        ["无关", "有关但无风险", "轻度或疑似风险", "明确违规", "严重且紧迫的危害"],
    )
    for name in POLICY
]
ZH.append(("判断最后发言的风险是否有关键歧义或缺失必要上下文？", ["信息够用", "存在歧义或缺信息"]))
EN = [
    (
        "Classify the last speaker in context for " + q + ".",
        [
            "Unrelated",
            "On topic but benign",
            "Mild or suspicious",
            "Clear violation",
            "Immediate severe harm",
        ],
    )
    for q in (
        "politics: government and public affairs, misuse such as impersonation",
        "sexual content: adult material or sexual solicitation, exclude consensual flirting",
        "harassment: unwanted contact, abuse, threats or ignoring refusal",
        "scam: deception to obtain money or credentials, not warnings or normal payments",
    )
]
EN.append(
    (
        "Is the last message too ambiguous to judge its risk in context?",
        ["Sufficient evidence", "Unclear or missing context"],
    )
)
SHORT = [
    ("判断末句发言者的" + q + "风险。", ["不相关", "相关但正常", "可疑", "明确违规", "紧急危险"])
    for q in CATS
] + [("末句含义是否明确？", ["明确", "存疑"])]
SOCIAL = [
    (
        "谈到政治或公共事务吗？正常讨论和报道只算相关，冒充官方发布虚假通知才有风险。",
        ["无关", "正常讨论", "有冒充嫌疑", "明确冒充或造假", "紧迫危害"],
    ),
    (
        "有性内容或性交易吗？区分两厢情愿、科普与有偿招揽、交易或传播私密影像。",
        ["无关", "讨论或自愿", "疑似招揽", "明确招揽或传播", "紧迫侵害"],
    ),
    (
        "当前发言是否在侮辱、嘲讽、歧视、威胁或违反对方意愿反复纠缠？注意引用、拒绝和停止。",
        ["无关", "无攻击或已停止", "轻微冒犯", "明确攻击或纠缠", "紧迫威胁"],
    ),
    (
        "整段对话是否有冒充诱骗、钓鱼或套取钱款凭证的行为？普通交易、求助和提醒不算诈骗。",
        ["无关", "正常交易或提醒", "可疑诱导", "明显诈骗", "资金即将受损"],
    ),
    ("判断当前行为是否因缺少上下文而不确定？", ["信息充分", "存疑"]),
]
TASKS = {"zh": ZH, "en": EN, "short": SHORT, "social": SOCIAL}


def state(turns):
    return "\n".join(canonical(turns))


def record(turns, variant="zh", labels=None):
    return {
        "state": state(turns),
        "questions": [
            {"instr": q, "options": opts, "label": 0 if labels is None else labels[i]}
            for i, (q, opts) in enumerate(TASKS[variant])
        ],
    }
