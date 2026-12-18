"""事实抽取（规则版最小内核）。

模型抽取接入前，本模块用**确定性规则**把一条 Episode 变成一个候选事实：
设施 → 状态 → 生效时刻 → 出处。规则版与模型版产出**同一形状**（见 spec.md 的
``FacilityState``），因此规则抽取可以直接作为模型不可达时的降级路径。

底线（与模型版一致）：

* 状态口径按交接语境的三词区分：已处置（维修动作做完）≠ 已恢复（已试运行可服务）
  ≠ 已签认（双方确认交接）；工单原文「已完成」只映射 **已处置**；
* 「已复位未试运行」「已修好待观察」一类**不判已恢复**，落到处置中；
* 时间解析不出 → ``unresolved_time=True``，**不猜**；
* 抽取结果只是**候选事实**，不推进任何业务状态。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..models import STATE_LABELS, Episode
from ..resolve.aliases import facility_id_for, facility_key
from .relative_time import parse_reference_time, resolve_relative, to_iso_z

#: (规则号, 状态, 触发词)——按顺序命中，先命中先定。
#: 反例规则排在最前：「已复位未试运行」不该被当成「已恢复」。
STATE_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("R-COUNTER", "处置中", ("已复位未试运行", "已修好待观察", "已恢复待确认", "未做通水试验", "观察中", "待观察")),
    ("R-RESTORED", "已恢复", ("已恢复", "恢复正常", "复检通过", "通水试验合格", "供水正常", "已修好", "已恢复供水")),
    ("R-DISPATCHED", "已派单", ("已派单", "已接单", "已报修", "已报设备科", "已通知设备科")),
    ("R-DONE", "已处置", ("已处置", "维修完成", "已完工", "已更换", "已完成", "已复位")),
    ("R-HANDLING", "处置中", ("处置中", "处理中", "维修中", "抢修中", "已联系", "已排查", "已封堵", "已清理")),
    ("R-OPEN", "未闭环", ("未闭环", "停水中", "停水", "故障", "未处理", "待处理", "渗水", "积水", "报警", "中断", "黑屏")),
)


@dataclass
class ExtractedFact:
    """一条候选事实（未写库、未推进任何业务状态）。"""

    facility_id: str
    facility_label: str
    state: str
    state_label: str
    valid_at: str | None
    unresolved_time: bool
    episode: dict[str, Any]
    rule_id: str
    note: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _state_from(state_word: str, restored_flag: str, text: str) -> tuple[str, str, str]:
    """判定状态 → ``(状态, 状态标签, 规则号)``。

    顺序：反例优先 → 是否恢复列 → 当前状态列 → 事件原文。
    """
    haystack = f"{state_word} {text}"

    # 反例优先：「已复位未试运行」「未做通水试验」一类不判已恢复，落到处置中。
    counter_state, counter_keywords = STATE_RULES[0][1], STATE_RULES[0][2]
    if any(keyword in haystack for keyword in counter_keywords):
        return counter_state, STATE_LABELS[counter_state], STATE_RULES[0][0]

    if restored_flag.strip() == "是":
        return "已恢复", STATE_LABELS["已恢复"], "R-FLAG"

    # 结构化的「当前状态」列优先于自由文本：它是当班登记人写下的口径
    for rule_id, state, keywords in STATE_RULES:
        if rule_id == "R-COUNTER":
            continue
        if state_word and any(keyword in state_word for keyword in keywords):
            return state, STATE_LABELS[state], rule_id

    # 列里没写死，才看事件原文
    for rule_id, state, keywords in STATE_RULES:
        if rule_id == "R-COUNTER":
            continue
        if any(keyword in text for keyword in keywords):
            return state, STATE_LABELS[state], rule_id

    return "未闭环", STATE_LABELS["未闭环"], "R-DEFAULT"


def extract_from_episode(episode: Episode) -> ExtractedFact | None:
    """把一条 Episode 抽成候选事实；无法绑定设施时返回 ``None``（该行进隔离区）。"""
    payload = episode.payload or {}
    mention = str(payload.get("facility_name") or "").strip()
    if not mention:
        return None

    area = str(payload.get("area") or "")
    key = facility_key(area, mention)
    facility_id = facility_id_for(key)

    state, state_label, rule_id = _state_from(
        str(payload.get("state_word") or ""),
        str(payload.get("restored_flag") or ""),
        episode.raw_text,
    )

    valid_at = episode.occurred_at
    unresolved_time = False
    note = None

    if not valid_at:
        anchor = parse_reference_time(episode.reference_time)
        match = resolve_relative(episode.raw_text, anchor)
        if match.valid_at is not None:
            valid_at = to_iso_z(match.valid_at)
            note = match.note
        else:
            unresolved_time = True
            note = match.note or "时间待人工确认"

    episode_ref = {
        "episode_id": episode.episode_id,
        "source_ref": episode.source_ref,
        "row_no": episode.row_no,
        "quote": episode.raw_text,
    }

    return ExtractedFact(
        facility_id=facility_id,
        facility_label=mention,
        state=state,
        state_label=state_label,
        valid_at=valid_at,
        unresolved_time=unresolved_time,
        episode=episode_ref,
        rule_id=rule_id,
        note=note,
        extra={"facility_key": key, "area": area},
    )
