"""截至此刻过滤与 FactResult 装配（T28）。

字段与源仓库 FactResult DTO 逐项对齐（valid_at / invalid_at / created_at /
expired_at / episodes[]），另加 facility_label 与 state_label。排序：valid_at 降序、
同刻按 facility_id 稳定排序。
"""

from __future__ import annotations

from datetime import datetime

from ..models import DRAFT_STATES, Fact, FactResult
from ..facts.relative_time import to_iso_z


def as_of_filter(facts: list[Fact], as_of: datetime, *, states: tuple[str, ...] = DRAFT_STATES) -> list[Fact]:
    """``valid_at ≤ as_of`` 且（``invalid_at`` 空或 ``> as_of``）。"""
    cutoff = to_iso_z(as_of)
    out = []
    for f in facts:
        if f.unresolved_time or not f.valid_at:
            continue
        if f.valid_at > cutoff:
            continue
        if f.invalid_at and f.invalid_at <= cutoff:
            continue
        if f.state not in states:
            continue
        out.append(f)
    out.sort(key=lambda f: f.facility_id)
    out.sort(key=lambda f: f.valid_at or "", reverse=True)
    return out


def assemble(facts: list[Fact], as_of: datetime, *, states: tuple[str, ...] = DRAFT_STATES) -> list[FactResult]:
    """装配输出行：每行 episodes[] 至少一条，含 episode_id/source_ref/row_no/quote。"""
    rows: list[FactResult] = []
    for f in as_of_filter(facts, as_of, states=states):
        if not f.episodes:
            continue  # 无依据的行不进稿
        primary = f.episodes[0]
        rows.append(FactResult(
            fact_id=f.fact_id, facility_id=f.facility_id, facility_label=f.facility_label,
            state=f.state, state_label=f.state_label, valid_at=f.valid_at,
            invalid_at=f.invalid_at, created_at=f.created_at, expired_at=f.expired_at,
            source_node_uuid=primary.get("episode_id", ""), target_node_uuid=f.facility_id,
            episodes=f.episodes,
        ))
    return rows
