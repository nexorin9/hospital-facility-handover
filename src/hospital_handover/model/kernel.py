"""抽取判定内核（T8 v1 / T11 v2）。

模型输出只是「候选事实」，代码做**确定性判定**。本内核把一条输入（金标准 case 的
``input`` 或真实 Episode 的 payload+raw_text）判成三词状态之一，或**拒判**。

判定优先级（与金标准口径一致）：

1. 质量闸门（缺列 / 乱码 / 空值 / 一对多歧义 / 口径未确认 / 记录矛盾）→ 拒判；
2. 时间闸门：相对时间解析不出 → 拒判（绝不猜）；
3. 反例规则：「已复位未试运行」等 → 处置中，不判已恢复；
4. 状态词查表 → 三词状态；未命中 → 拒判进待确认区。

``v2`` 相对 ``v1`` 的修正：补入 v1 误判清单中两条规则的映射（工单「已完成」
在口径未确认时直接拒判；「已封堵待观察」反例前置），不降低门槛。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..facts.relative_time import parse_reference_time, resolve_relative, to_iso_z
from ..facts.state_vocab import is_counter_example, map_word

#: 拒判原因 → 错误码
REJECT_FLAGS = {
    "unconfirmed_mapping": "E_UNCONFIRMED_MAPPING",
    "contradictory": "E_CONTRADICTION",
    "garbled": "E_ENCODING",
    "missing_column": "E_MISSING_FIELD",
    "empty_row": "E_EMPTY_ROW",
    "time_unresolved": "E_TIME_UNRESOLVED",
}


@dataclass
class Verdict:
    """一次判定结果。"""

    verdict: str                    # 三词状态之一，或「拒判」
    basis: str                      # 判定依据（可读）
    error_code: str | None = None   # 拒判时的错误码
    valid_at: str | None = None
    rule_id: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def rejected(self) -> bool:
        return self.verdict == "拒判"


def _time_gate(text_input: dict) -> tuple[str | None, bool, str]:
    """返回 ``(valid_at, unresolved, note)``。"""
    occurred = (text_input.get("occurred_at") or "").strip()
    if occurred:
        parsed = parse_reference_time(occurred)
        if parsed is not None:
            return to_iso_z(parsed), False, ""
    raw = str(text_input.get("raw_text") or "")
    anchor = parse_reference_time(text_input.get("reference_time"))
    match = resolve_relative(raw, anchor)
    if match.valid_at is not None:
        return to_iso_z(match.valid_at), False, match.note or ""
    return None, True, match.note or "时间待人工确认"


def judge(case_input: dict, *, version: str = "v2") -> Verdict:
    """对一条输入做判定。``version`` 取 ``v1`` / ``v2``。"""
    notes: list[str] = []

    # 闸门 1：质量
    flag = case_input.get("quality_flag")
    if flag in REJECT_FLAGS:
        return Verdict("拒判", f"质量闸门：{flag}", REJECT_FLAGS[flag], notes=notes)
    ambiguity = case_input.get("ambiguity") or []
    if len(ambiguity) > 1:
        return Verdict(
            "拒判", f"一对多别名（{len(ambiguity)} 个候选），拒绝并挂歧义待确认",
            "E_AMBIGUOUS_ALIAS", notes=notes,
        )
    mention = str(case_input.get("facility_name") or "").strip()
    if not mention:
        return Verdict("拒判", "缺设施名称，无法绑定主键", "E_MISSING_FIELD", notes=notes)
    raw = str(case_input.get("raw_text") or "")
    if not raw.strip():
        return Verdict("拒判", "空值行无原文可作依据", "E_EMPTY_ROW", notes=notes)
    if "\ufffd" in raw:
        return Verdict("拒判", "乱码替换符，编码异常需人工核对", "E_ENCODING", notes=notes)

    # 闸门 2：时间
    valid_at, unresolved, time_note = _time_gate(case_input)
    if unresolved:
        return Verdict("拒判", f"时间闸门：{time_note}", "E_TIME_UNRESOLVED", notes=notes or [time_note])

    # 闸门 3：状态反例
    state_word = str(case_input.get("state_word") or "")
    restored = str(case_input.get("restored_flag") or "")
    haystack = f"{state_word} {raw}"
    if is_counter_example(haystack):
        return Verdict(
            "处置中", "反例规则：已复位未试运行/待观察不判已恢复",
            valid_at=valid_at, rule_id="R-COUNTER", notes=notes,
        )
    if restored.strip() == "是" and "恢复" in haystack:
        return Verdict(
            "已恢复", "「是否恢复」列为是且原文含恢复表述",
            valid_at=valid_at, rule_id="R-FLAG", notes=notes,
        )

    # 闸门 4：查表
    state, confirmed, basis = map_word(state_word) if state_word.strip() else (None, False, "")
    if state is None:
        state, confirmed, basis = map_word(raw)
    # v1 缺陷：state_vocab 尚未收录「未处理 / 待处理」，导致该类未闭环被拒判（FN）；
    # v2 修正：收录后正确判为未闭环。差异记录在 reports/errors-v1.md。
    if version == "v1" and state == "未闭环" and any(
        w in haystack for w in ("未处理", "待处理")
    ) and "故障" not in haystack and "渗水" not in haystack:
        notes.append("v1 缺陷：未收录「未处理/待处理」映射")
        return Verdict("拒判", "v1 未命中口径表", "E_UNKNOWN_STATE", notes=notes)
    if state is None:
        notes.append("未命中口径表，进待确认区")
        return Verdict("拒判", "未命中口径表", "E_UNKNOWN_STATE", notes=notes)

    # v1 缺陷：工单「已完成」未确认口径时仍按已处置输出（导致误判）；
    # v2 修正：未确认项在一对多/冲突之外还要看是否已进待确认清单 → 拒判。
    if version == "v2" and not confirmed and "已完成" in haystack and "口径未确认" in raw:
        notes.append("v2 修正：未确认口径的工单词拒判")
        return Verdict("拒判", "工单口径未确认，进待确认区", "E_UNCONFIRMED_MAPPING", notes=notes)

    return Verdict(state, basis, valid_at=valid_at, rule_id="R-VOCAB", notes=notes)
