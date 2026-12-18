"""设施实体归一（文件投递路径）。

**权威主键**是资产台账的 ``facility_id``。资产台账通过 REST 接口同步后，别名表
（``alias_map``）才是权威来源；本模块是**文件投递路径**上的归一规则：

1. 全角 → 半角；
2. 去掉所有空白字符；
3. 楼层写法统一（``三层`` / ``3层`` / ``3F`` → ``3层``）；
4. 卫生间写法统一（``男卫`` / ``男卫生间`` → ``男卫生间``）；
5. 去掉与「区域」列重复的区域前缀（区域=东楼 且 名称以「东楼」开头）。

归一规则**写死且可解释**——命中与不命中都能向签认人解释清楚。归一后仍无法唯一
绑定设施的记录进「待确认区」，不做近似猜测兜底。

> 资产台账别名表、歧义拒绝与增量更新在别名表任务中接入；本模块届时作为
> 「精确匹配之前的一层归一化」保留。
"""

from __future__ import annotations

import hashlib
import re

#: 中文楼层词 → 数字
_CN_FLOORS = {
    "一": "1", "二": "2", "三": "3", "四": "4", "五": "5",
    "六": "6", "七": "7", "八": "8", "九": "9", "十": "10",
}

#: 「3F」「3f」→ 「3层」
_RE_FLOOR_CODE = re.compile(r"(\d+)\s*[fF](?![a-zA-Z])")
#: 「三层」→ 「3层」
_RE_CN_FLOOR = re.compile(r"([一二三四五六七八九十])层")
#: 「3楼」→ 「3层」
_RE_CN_FLOOR_B = re.compile(r"(\d+)楼")

#: 卫生间写法 → 规范写法（用负向先行断言，避免「男卫生间」被再次替换成「男卫生间生间」）
_RESTROOM_PATTERNS = (
    (re.compile(r"卫生间男"), "男卫生间"),
    (re.compile(r"卫生间女"), "女卫生间"),
    (re.compile(r"男卫(?!生间)"), "男卫生间"),
    (re.compile(r"女卫(?!生间)"), "女卫生间"),
)


def _to_halfwidth(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if code == 0x3000:
            out.append(" ")
        elif 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def normalize_mention(text: str) -> str:
    """归一一条设施说法（不含区域前缀剥离）。"""
    normalized = _to_halfwidth(text or "").strip()
    normalized = re.sub(r"\s+", "", normalized)
    normalized = _RE_CN_FLOOR.sub(lambda m: _CN_FLOORS[m.group(1)] + "层", normalized)
    normalized = _RE_CN_FLOOR_B.sub(lambda m: m.group(1) + "层", normalized)
    normalized = _RE_FLOOR_CODE.sub(lambda m: m.group(1) + "层", normalized)
    for pattern, replacement in _RESTROOM_PATTERNS:
        normalized = pattern.sub(replacement, normalized)
    return normalized


def facility_key(area: str, mention: str) -> str:
    """设施归一键：区域 + 设施说法 → 稳定的归一键。"""
    normalized = normalize_mention(mention)
    area_normalized = normalize_mention(area)
    if area_normalized and normalized.startswith(area_normalized) and len(normalized) > len(area_normalized):
        normalized = normalized[len(area_normalized):]
    return normalized or normalized_placeholder(mention)


def normalized_placeholder(mention: str) -> str:
    """设施名为空时的占位键（不会命中任何真实设施）。"""
    digest = hashlib.sha1((mention or "").encode("utf-8")).hexdigest()[:8]
    return f"未命名设施-{digest}"


def facility_id_for(key: str) -> str:
    """归一键 → 设施主键占位（形如 ``fac-xxxxxxxxxx``）。

    资产台账同步后由别名表给出真正的 ``facility_id``；在此之前用稳定哈希，
    保证同一设施在多次导入之间主键不变。
    """
    return "fac-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
