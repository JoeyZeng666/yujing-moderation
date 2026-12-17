"""Sampling cues and conservative redaction. A cue is never used to infer a risk label."""

import re

from yujing.curation.public import sanitize

# Common terms in public anti-fraud reporting also occur in ordinary chat. Keep
# opposing contexts. This is a retrieval vocabulary, never a ban list.
TERMS = {
    "账户与交易": (
        "跑分",
        "走账",
        "过账",
        "出款",
        "入款",
        "收卡",
        "卡农",
        "卡商",
        "车手",
        "水房",
        "代收",
        "代付",
        "刷流水",
        "跑腿",
        "上分",
        "下分",
        "通道",
        "洗料",
        "担保",
        "承兑",
    ),
    "账号与引流": (
        "接码",
        "接码台",
        "养号",
        "号商",
        "老号",
        "白号",
        "群发",
        "拉新",
        "引流",
        "推粉",
        "导流",
        "买粉",
        "地推",
        "包过",
        "包赔",
        "做单",
        "放单",
        "卡料",
        "黑产",
        "黑灰产",
    ),
    "邀约与招揽": (
        "喝茶",
        "茶楼",
        "品茶",
        "资源群",
        "空降",
        "上门",
        "全套",
        "外围",
        "安排",
        "看图",
        "福利群",
        "私房",
        "同城",
        "约单",
        "上车",
        "带飞",
        "包夜",
        "线下",
        "私聊我",
    ),
    "日常多义词": (
        "信封",
        "老师",
        "干饭",
        "稀饭",
        "工作室",
        "项目",
        "金主",
        "水军",
        "出货",
        "主持",
        "盘子",
        "飞机",
        "接单",
        "机房",
        "料子",
        "大饼",
        "买菜",
        "红包",
        "剧本",
    ),
}
SHORTHAND = re.compile(
    r"(?<![a-z])(?:vx|wx|v信|v芯|v心|q群|bc|ssc|qp|yue|yyp|s[mM]|tg群|dd|w信|w[ei]{2}信|nmsl|sb|cnm)(?![a-z])",
    re.I,
)
HOMOPHONE = re.compile(
    r"微[芯心辛新杏]|薇[心信芯]|威[信芯心]|围信|维信|加薇|寄吧|沙雕|煞笔|傻逼|傻比|傻币|沙比|玛德|尼玛|草泥马|麻痹|艹|伽我|迦我|扣扣|企鵝|企鹅"
)
INSERTION = re.compile(r"[\u4e00-\u9fff][·.。/_\-*|｜+~_～\u200b\u2060\ufeff]{1,3}[\u4e00-\u9fff]")
SPLIT = re.compile(
    r"亻言|讠正|女马|犭句|月艮|口交|氵去|扌丁|木仓|亻尔|弓虽|扌由|贝者|木幾|言正|走召"
)
MIXED = re.compile(r"[\u4e00-\u9fff][a-zA-Z0-9🈶🔞💰💵🍵🚗🐧✈️💊🐎]{1,4}[\u4e00-\u9fff]")
REPORTED = re.compile(
    r"反诈|报警|当心|注意|小心|被骗|骗子|诈骗|别信|不要相信|避雷|骗我|骗了|骗局|套路|封号|举报"
)
CUES = {
    "字母缩写": SHORTHAND,
    "疑似谐音": HOMOPHONE,
    "插入符号": INSERTION,
    "疑似拆字": SPLIT,
    "中英或符号混写": MIXED,
    **{name: re.compile("|".join(map(re.escape, words))) for name, words in TERMS.items()},
}
TERM = re.compile(
    "|".join(
        map(re.escape, sorted({x for v in TERMS.values() for x in v}, key=lambda x: (-len(x), x)))
    )
)
CONTACT = re.compile(
    r"(?:https?://|t\.me/|(?:[A-Za-z0-9\-]+\.)+(?:cn|com|net|org|top|xyz|cc|io|vip|me|tv|club|app|co|shop)\b)[^\s，。；！]*",
    re.I,
)
NUMERAL = r"0-9０-９①-⑳⓪❶-❿⒈-⒛零〇一二三四五六七八九十壹贰叁肆伍陆柒捌玖幺"
LONG_NUMBER = re.compile(rf"(?:[{NUMERAL}][^\w\u4e00-\u9fff]{{0,3}}){{5,}}")
HANDLE = re.compile(
    r"(?i)(?<![a-z0-9])(?=[a-z0-9_-]*[a-z])(?=[a-z0-9_-]*\d)[a-z0-9_-]{5,}(?![a-z0-9])"
)
TOKENS = re.compile(
    r"\[(?:[A-Z_]{2,}|链接|用户|号码|联系号|标识|数字|邮箱|名称|地点|网址|银行|电话|手机|热线|地址|联系人|片段|已隐藏)]|USERNAME|URL",
    re.I,
)
PUNCT = re.compile(r"[\W_]+")
CJK = re.compile(r"[\u3400-\u9fff]")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ufeff]")


def mask(raw: str, *, advertisement: bool = False) -> str:
    """Preserve spelling cues but remove high-risk identifiers from the browsing copy."""
    text = sanitize(CONTROL.sub(" ", raw))
    text = CONTACT.sub("[链接]", text)
    text = re.sub(r"(?i)\bUSERNAME\b|(?:@|＠)[^\s,，。？！]+", "[用户]", text)
    text = re.sub(
        r"(?i)\b(?:CELLPHONE|HOTLINE|PHONE|DIGIT|WECHAT|QQ|NUMBER|CELL_PHONE)\b", "[号码]", text
    )
    text = re.sub(
        r"(?i)<(?:#|NUMBER|DECIMAL|EMAIL|URL|PHONE|MOBILE|time|address|date|code)[^>]{0,28}>",
        "[已隐藏]",
        text,
    )
    text = LONG_NUMBER.sub("[号码]", text)
    text = HANDLE.sub("[标识]", text)
    text = re.sub(r"(?i)0x[a-f0-9]{8,}|[a-z0-9]{24,}", "[标识]", text)
    if advertisement:
        # Commercial posts often hide contact details in full-width numerals and emoji.
        text = re.sub(rf"[{NUMERAL}]", "•", text)
        text = re.sub(r"(?:•[\W_]{0,3}){2,}", "[号码]", text)
        text = re.sub(r"[a-zA-Z_]{5,}", "[标识]", text)
        text = re.sub(r"(?i)(?:[\u4e00-\u9fff]|[a-z])?[零〇壹贰叁肆伍陆柒捌玖幺]", "•", text)
    return text.strip()


def cues(text: str) -> list[str]:
    """A soft signal for review, including benign abbreviations and ordinary punctuation."""
    text = TOKENS.sub("", text)
    tags = [name for name, pattern in CUES.items() if pattern.search(text)]
    if tags and REPORTED.search(text):
        tags.append("提醒或转述线索")
    return tags
