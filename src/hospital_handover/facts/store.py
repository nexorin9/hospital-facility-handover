"""事实存储：写事实、算有效期、作废旧事实。

**旧事实作废而非删除**：新事实到达且生效时刻更晚时，旧事实写上 ``invalid_at``
（不再成立的时刻）与 ``expired_at``（被作废的时刻），并记 ``superseded_by``，
旧行仍留在账里可回溯「这条结论后来被什么推翻」。
"""

from __future__ import annotations

import sqlite3

from ..models import Fact, sha256_hex, utcnow_iso
from ..storage.db import insert_fact, load_facts
from .extract import ExtractedFact


def fact_id_for(facility_id: str, state: str, valid_at: str | None, episode_id: str) -> str:
    """事实唯一键：同一设施同一状态同一生效时刻同一出处 → 同一事实。"""
    return sha256_hex(facility_id, state, valid_at or "", episode_id)


def write_fact(conn: sqlite3.Connection, extracted: ExtractedFact) -> Fact:
    """把一条候选事实写进事实账，并作废同一设施的更早结论。"""
    fact = Fact(
        fact_id=fact_id_for(
            extracted.facility_id, extracted.state, extracted.valid_at, extracted.episode["episode_id"]
        ),
        facility_id=extracted.facility_id,
        facility_label=extracted.facility_label,
        state=extracted.state,
        state_label=extracted.state_label,
        valid_at=extracted.valid_at,
        invalid_at=None,
        expired_at=None,
        reference_time=None,
        episodes=[extracted.episode],
        superseded_by=None,
        unresolved_time=extracted.unresolved_time,
        created_at=utcnow_iso(),
    )
    insert_fact(conn, fact)
    apply_temporal_invalidation(conn, fact)
    return fact


def apply_temporal_invalidation(conn: sqlite3.Connection, new_fact: Fact) -> list[str]:
    """作废同一设施里生效更早、且尚未失效的事实。

    判定算子：``existing.valid_at < new_fact.valid_at`` ⇒ ``existing.invalid_at =
    new_fact.valid_at``、``existing.expired_at = now``、``existing.superseded_by =
    new_fact.fact_id``。

    * 生效时刻**相同**的两条结论不互相作废——那是矛盾，交人工裁决；
    * ``valid_at`` 为空（时间待人工确认）的事实不参与时间比较，仍留在待确认区；
    * 旧事实行不删除，只写失效字段。
    """
    now = utcnow_iso()
    existing = load_facts(conn)
    same_facility = [f for f in existing if f.facility_id == new_fact.facility_id]

    from .invalidation import decide_invalidation

    decisions = decide_invalidation(same_facility, new_fact, now=now)
    for decision in decisions:
        conn.execute(
            "UPDATE facts SET invalid_at = ?, expired_at = ?, superseded_by = ? WHERE fact_id = ?",
            (decision.invalid_at, decision.expired_at, decision.superseded_by, decision.old_fact_id),
        )
    if decisions:
        conn.commit()
    return [d.old_fact_id for d in decisions]


def all_facts(conn: sqlite3.Connection) -> list[Fact]:
    """读出事实账全部事实（含已作废的）。"""
    return load_facts(conn)
