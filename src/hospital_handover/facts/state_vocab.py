"""状态三词口径映射与冲突裁决（T10 / T7）。

交接语境里最容易读错的一处：**已处置**（维修动作做完）≠ **已恢复**（已试运行可服务）
≠ **已签认**（双方确认交接）。工单系统的「已完成」只映射**已处置**，绝不映射已恢复。
每条映射带依据来源与确认状态（已确认 / 待确认）；无院内书面依据的项标
「经验推断·待确认」并进待确认清单。

制度依据：`domain/corpus/.../医疗质量安全核心制度要点18项全文.html`
（国卫医发〔2018〕8 号）五、值班和交接班制度 (二)8 —— 交接内容须双方签字确认。
"""

from __future__ import annotations

from dataclasses import dataclass

#: 规范状态全集
CANONICAL_STATES = ("未闭环", "已派单", "处置中", "已处置", "已恢复", "已签认")

#: 反例词：出现这些词一律不判「已恢复」，落到「处置中」
COUNTER_EXAMPLES = (
    "已复位未试运行", "已修好待观察", "已恢复待确认", "未做通水试验",
    "待观察", "观察中", "待复检", "待验收",
)


@dataclass(frozen=True)
class Mapping:
    word: str
    state: str
    confirmed: bool
    basis: str


# 原文词 → (规范状态, 是否院内确认, 依据)
# 「工单已完成 → 已处置」依据 spec.md 规则表：经验推断·待确认（需后勤科确认）。
STATE_MAP: tuple[Mapping, ...] = (
    Mapping("未闭环", "未闭环", True, "核心制度·值班交接：未闭环事项须专册记录"),
    Mapping("停水中", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("故障", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("渗水", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("积水", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("报警", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("中断", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("黑屏", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("未处理", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("待处理", "未闭环", True, "核心制度·查对制度：设施状态须可当场查证"),
    Mapping("已派单", "已派单", True, "交接流程中间态（院方值班口径）"),
    Mapping("已接单", "已派单", True, "交接流程中间态（院方值班口径）"),
    Mapping("已报修", "已派单", True, "交接流程中间态（院方值班口径）"),
    Mapping("已报设备科", "已派单", True, "交接流程中间态（院方值班口径）"),
    Mapping("已通知设备科", "已派单", True, "交接流程中间态（院方值班口径）"),
    Mapping("处置中", "处置中", True, "交接流程中间态（院方值班口径）"),
    Mapping("处理中", "处置中", True, "交接流程中间态（院方值班口径）"),
    Mapping("维修中", "处置中", True, "交接流程中间态（院方值班口径）"),
    Mapping("抢修中", "处置中", True, "交接流程中间态（院方值班口径）"),
    Mapping("已联系", "处置中", True, "交接流程中间态（院方值班口径）"),
    Mapping("已排查", "处置中", True, "交接流程中间态（院方值班口径）"),
    Mapping("已封堵", "处置中", True, "交接流程中间态（院方值班口径）"),
    Mapping("已处置", "已处置", True, "维修动作完成，未试运行"),
    Mapping("维修完成", "已处置", True, "维修动作完成，未试运行"),
    Mapping("已完工", "已处置", True, "维修动作完成，未试运行"),
    Mapping("已更换", "已处置", True, "维修动作完成，未试运行"),
    Mapping("已复位", "已处置", True, "维修动作完成，未试运行（反例优先）"),
    Mapping("已完成", "已处置", False, "经验推断·待确认：工单系统口径，需后勤科书面确认；绝不映射已恢复"),
    Mapping("已恢复", "已恢复", True, "已试运行且可正常服务"),
    Mapping("恢复正常", "已恢复", True, "已试运行且可正常服务"),
    Mapping("复检通过", "已恢复", True, "已试运行且可正常服务"),
    Mapping("通水试验合格", "已恢复", True, "已试运行且可正常服务"),
    Mapping("供水正常", "已恢复", True, "已试运行且可正常服务"),
    Mapping("已修好", "已恢复", True, "已试运行且可正常服务（无反例时）"),
    Mapping("已签认", "已签认", True, "国卫医发〔2018〕8号 五(二)8：双方签字确认"),
)


def map_word(word: str) -> tuple[str | None, bool, str]:
    """原文词 → ``(规范状态, 是否确认, 依据)``；未命中返回 ``(None, False, 依据)``。"""
    text = (word or "").strip()
    if not text:
        return None, False, "原文词为空"
    for mapping in STATE_MAP:
        if mapping.word in text:
            return mapping.state, mapping.confirmed, mapping.basis
    return None, False, "未命中口径表，进待确认区"


def is_counter_example(text: str) -> bool:
    """命中反例（如「已复位未试运行」）→ 不得判已恢复。"""
    return any(word in (text or "") for word in COUNTER_EXAMPLES)


def pending_items() -> list[Mapping]:
    """待确认清单：所有 ``confirmed=False`` 的映射项。"""
    return [m for m in STATE_MAP if not m.confirmed]


def resolve_conflict(left: str, right: str) -> tuple[str, str]:
    """同设施同时间窗两条结论冲突时的确定性裁决。

    规则（依据 spec.md 规则表 + 源实现 resolve_edge_contradictions 思想）：
    1. 状态有明确优先级（已签认 > 已恢复 > 已处置 > 处置中 > 已派单 > 未闭环）——
       仅在两条**同刻同窗**时必须裁决时使用，且结果标注「冲突已裁决」；
    2. 时间窗不相交则并存（由调用方按 valid_at 区分，不在本函数处理）。
    """
    priority = {s: i for i, s in enumerate(CANONICAL_STATES)}
    winner = left if priority.get(left, -1) >= priority.get(right, -1) else right
    return winner, "同刻冲突按状态优先级裁决（依据：状态生命周期单向递进）"
