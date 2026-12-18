"""相对时间解析：院内口语表达 → 绝对时刻。

口径：

* 锚点是**班次锚点** ``reference_time``，不是「现在」；
* 一律输出 ISO-8601 带 ``Z``；naive 视为 UTC（与源产品的时刻口径一致）；
* **解析不出就挂起**，标记 ``unresolved_time``，绝不猜一个时间填上。

已支持的院内说法（本轮为最小集）：

======================  ==========================================
表达                    解析结果
======================  ==========================================
昨夜十点 / 昨晚八点     上一自然日 22:00 / 20:00（夜间语境 +12）
昨夜一点                **挂起**（凌晨 1 点与下午 1 点都讲得通）
今早七点 / 早上七点     当日 07:00
凌晨两点                当日 02:00
交班前                  班次锚点本身（交班时刻）
前些天 / 具体时间记不清  **挂起**
======================  ==========================================
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

#: 中文数字 → 阿拉伯数字
_CN_DIGITS = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}

_CLOCK = r"([零〇一二两三四五六七八九十\d]{1,3})\s*[点时]"

#: (规则名, 正则, 语境)
_REL_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    ("昨夜", re.compile(r"(?:昨夜|昨晚|昨儿|昨天夜里)\s*" + _CLOCK), "night"),
    ("今夜", re.compile(r"(?:今夜|今晚|今天夜里)\s*" + _CLOCK), "night"),
    ("傍晚", re.compile(r"(?:傍晚|晚上)\s*" + _CLOCK), "night"),
    ("今早", re.compile(r"(?:今早|今晨|今天早上|早上)\s*" + _CLOCK), "morning"),
    ("凌晨", re.compile(r"凌晨\s*" + _CLOCK), "early"),
    ("交班前", re.compile(r"交班前"), "anchor"),
)


@dataclass
class RelativeMatch:
    """相对时间表达的一次解析结果。"""

    valid_at: datetime | None
    unresolved: bool
    matched: str | None = None
    note: str | None = None


def parse_reference_time(value: str | datetime | None) -> datetime | None:
    """解析班次锚点 / 查询时刻：ISO-8601，带 ``Z`` 视作 UTC，naive 视为 UTC。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def to_iso_z(value: datetime) -> str:
    """naive 视为 UTC，统一输出 ISO-8601 带 ``Z``。"""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cn_number(text: str) -> int | None:
    """中文数字（十、十一、二十三…）转整数；不是数字则返回 ``None``。"""
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if "十" in text:
        head, _, tail = text.partition("十")
        high = _CN_DIGITS.get(head, 1) if head else 1
        low = _CN_DIGITS.get(tail, 0) if tail else 0
        return high * 10 + low
    if len(text) == 1:
        return _CN_DIGITS.get(text)
    return None


def _night_hour(hour: int) -> int | None:
    """夜间语境的钟点 → 24 小时制；1–5 点两种读法都成立，返回 ``None``（挂起）。"""
    if hour == 10:
        return 22  # 「昨夜十点」＝ 22:00
    if 6 <= hour <= 11:
        return hour + 12  # 「晚上八点」＝ 20:00
    return None


def resolve_relative(text: str, reference_time: datetime) -> RelativeMatch:
    """把院内口语相对表达解析成绝对时刻。

    :param text: 含相对表达的原文片段
    :param reference_time: 班次锚点（naive 视为 UTC）
    """
    if reference_time is None:
        return RelativeMatch(None, True, None, "缺班次锚点，相对时间无法解析")
    anchor = reference_time if reference_time.tzinfo else reference_time.replace(tzinfo=timezone.utc)

    for rule_name, pattern, context in _REL_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        if context == "anchor":
            return RelativeMatch(anchor, False, rule_name, "「交班前」按班次锚点处理")
        hour = cn_number(match.group(1))
        if hour is None:
            continue
        if context == "night":
            resolved = _night_hour(hour)
            if resolved is None:
                return RelativeMatch(
                    None, True, rule_name, "夜间 1–5 点两种读法都成立，留给人工确认"
                )
            base = anchor.date() - timedelta(days=1)
        elif context == "morning":
            resolved = hour
            base = anchor.date()
        else:  # early
            resolved = hour
            base = anchor.date()
        return RelativeMatch(
            datetime(base.year, base.month, base.day, resolved, 0, tzinfo=timezone.utc),
            False,
            rule_name,
            f"以班次锚点 {to_iso_z(anchor)} 为基准解析",
        )

    return RelativeMatch(None, True, None, "未匹配到已知相对时间表达")
