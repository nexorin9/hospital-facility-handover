"""状态生命周期状态机（T7）。

``未闭环 → 已派单 → 处置中 → 已恢复 → 已签认``。
每次流转写一条**新事实**并让旧事实失效（不删）；非法转换被拒绝并记错误码。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import Fact, sha256_hex, utcnow_iso

#: 允许的流转（from → to）
TRANSITIONS: dict[str, set[str]] = {
    "未闭环": {"已派单"},
    "已派单": {"处置中"},
    "处置中": {"已恢复"},
    "已恢复": {"已签认"},
    "已签认": set(),
}

ERR_ILLEGAL_TRANSITION = "ILLEGAL_STATE_TRANSITION"
ERR_SAME_STATE = "SAME_STATE_NOOP"


@dataclass(frozen=True)
class TransitionResult:
    ok: bool
    new_fact: Fact | None
    error_code: str | None
    message: str


def can_transit(old: str, new: str) -> bool:
    return new in TRANSITIONS.get(old, set())


def transit(
    old_fact: Fact,
    *,
    new_state: str,
    valid_at: str,
    episode_ref: dict,
    facility_label: str | None = None,
    reference_time: str | None = None,
) -> TransitionResult:
    """执行一次状态流转：合法则构造新事实（调用方负责写库与作废旧事实）。"""
    if old_fact.state == new_state:
        return TransitionResult(False, None, ERR_SAME_STATE, "状态未变化，不产生新事实")
    if not can_transit(old_fact.state, new_state):
        return TransitionResult(
            False,
            None,
            ERR_ILLEGAL_TRANSITION,
            f"非法状态转换：{old_fact.state} → {new_state}（仅允许 {sorted(TRANSITIONS.get(old_fact.state, set()))}）",
        )
    from ..models import STATE_LABELS

    new_fact = Fact(
        fact_id=sha256_hex(
            old_fact.facility_id, new_state, valid_at,
            str(episode_ref.get("episode_id", "")), "transition",
        ),
        facility_id=old_fact.facility_id,
        facility_label=facility_label or old_fact.facility_label,
        state=new_state,
        state_label=STATE_LABELS.get(new_state, new_state),
        valid_at=valid_at,
        invalid_at=None,
        expired_at=None,
        reference_time=reference_time,
        episodes=[episode_ref],
        superseded_by=None,
        created_at=utcnow_iso(),
    )
    return TransitionResult(True, new_fact, None, "")
