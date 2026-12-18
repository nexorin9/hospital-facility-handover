"""口语提问 → 检索意图装配（T30）。

把值班员一句口语变成检索意图：设施范围 / 状态范围 / 时间范围 / 问题类型 / 是否要依据。
无法解析时兜底为「列出截至此刻全部未闭环项」，并提示理解有歧义。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Intent:
    facility_scope: str = "全院"
    facility_names: list[str] = field(default_factory=list)
    state_scope: str = "未闭环"
    time_scope: str = "此刻"
    question_type: str = "列清单"
    need_evidence: bool = False
    understood: bool = True
    explanation: str = ""

    def describe(self) -> str:
        return (f"范围={self.facility_scope} / 状态={self.state_scope} / "
                f"时点={self.time_scope} / 类型={self.question_type}")


FACILITY_HINTS = ("东楼", "西楼", "门诊", "住院一部", "住院二部", "医技楼", "行政楼", "食堂", "3号楼", "三号楼")
RESTORED_WORDS = ("已恢复", "恢复了", "修好了", "能用")
OPEN_WORDS = ("没恢复", "未恢复", "没修好", "未闭环", "还有什么", "还有哪些", "遗留")


def parse_intent(question: str) -> Intent:
    """规则化解析：关键词与设施名匹配 → 意图；无法解析走兜底。"""
    q = (question or "").strip()
    if not q:
        return Intent(understood=False, explanation="空白提问，按全院未闭环清单处理")

    facilities = [name for name in FACILITY_HINTS if name in q]
    scope = facilities[0] if facilities else "全院"

    if any(w in q for w in RESTORED_WORDS) and not any(w in q for w in OPEN_WORDS):
        state = "已恢复"
    elif any(w in q for w in OPEN_WORDS):
        state = "未闭环"
    else:
        state = "未闭环"

    if "昨晚" in q or "昨夜" in q or "昨天" in q:
        time_scope = "昨夜"
    elif "此刻" in q or "现在" in q or "当前" in q:
        time_scope = "此刻"
    else:
        time_scope = "此刻"

    qtype = "查某设施" if facilities and ("吗" in q or "？" in q or "?" in q) else "列清单"
    need_ev = any(w in q for w in ("依据", "哪一行", "出处", "凭什么", "原始"))

    understood = bool(facilities or any(w in q for w in OPEN_WORDS + RESTORED_WORDS))
    explanation = "本次理解：" + f"范围={scope} / 状态={state} / 时点={time_scope}"
    if not understood:
        explanation += "（理解有歧义，已退化为全院未闭环清单）"
    return Intent(
        facility_scope=scope, facility_names=facilities, state_scope=state,
        time_scope=time_scope, question_type=qtype, need_evidence=need_ev,
        understood=understood, explanation=explanation,
    )
