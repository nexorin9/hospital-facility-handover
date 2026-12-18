"""歧义拒绝与待确认区（T23）。

一个别名指向多个 facility_id 时不猜：拒绝该条并挂「歧义待确认」，交设备/设施科
人工消歧。误挂比误判更危险——「歧义条目绝不进现状稿」是装配层的**不变式**，
用断言守住而不是靠代码走查。
"""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ..models import utcnow_iso
from .registry import add_alias, resolve

ERR_AMBIGUOUS = "E_AMBIGUOUS_ALIAS"


@dataclass(frozen=True)
class ResolveOutcome:
    facility_id: str | None
    rejected: bool
    error_code: str | None
    candidates: list[str]
    basis: str


def resolve_or_reject(conn: sqlite3.Connection, mention: str, area: str = "") -> ResolveOutcome:
    """归一一条说法；一对多 → 拒绝并产出歧义记录。"""
    fid, candidates = resolve(conn, mention, area)
    if len(candidates) > 1:
        return ResolveOutcome(
            None, True, ERR_AMBIGUOUS, candidates,
            f"说法「{mention}」指向 {len(candidates)} 个设施主键，交设备/设施科消歧",
        )
    return ResolveOutcome(fid, False, None, candidates, f"归一到 {fid}（唯一）")


def record_ambiguity(conn: sqlite3.Connection, mention: str, outcome: ResolveOutcome) -> int:
    """歧义记录落 pending_ambiguity 表，返回记录 id。"""
    cur = conn.execute(
        "INSERT INTO pending_ambiguity(raw_mention, alias_key, candidates, basis, resolved, created_at) "
        "VALUES (?,?,?,?,0,?)",
        (mention, mention, ",".join(outcome.candidates), outcome.basis, utcnow_iso()),
    )
    conn.commit()
    return int(cur.lastrowid)


def disambiguate(conn: sqlite3.Connection, alias: str, facility_id: str) -> None:
    """人工消歧：别名 → 选定 facility_id，写回 alias_map 并标记歧义记录已解决。"""
    add_alias(conn, alias, facility_id, source="manual_disambiguation")
    conn.execute(
        "UPDATE pending_ambiguity SET resolved=1, chosen_id=? WHERE alias_key=?",
        (facility_id, alias),
    )
    conn.commit()


def export_pending(conn: sqlite3.Connection, path: str | Path) -> Path:
    """导出待确认区 reports/ambiguity-pending.csv。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = conn.execute(
        "SELECT raw_mention, candidates, basis, resolved FROM pending_ambiguity ORDER BY id"
    ).fetchall()
    with p.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["raw_mention", "candidates", "basis", "resolved"])
        for r in rows:
            w.writerow([r["raw_mention"], r["candidates"], r["basis"], r["resolved"]])
    return p


def assert_no_ambiguity_in_draft(facts: list, outcomes: list[ResolveOutcome]) -> None:
    """装配层不变式：歧义条目绝不进现状稿。

    :param facts: 已装配的现状稿行（FactResult 或含 facility_id 的对象）
    :param outcomes: 本批归一结果
    """
    rejected_ids = {o.facility_id for o in outcomes if o.rejected and o.facility_id}
    candidates_of_rejected = {
        c for o in outcomes if o.rejected for c in o.candidates
    }
    for row in facts:
        fid = getattr(row, "facility_id", None)
        assert fid not in rejected_ids, "装配不变式被破坏：歧义条目进入了现状稿"
        assert fid not in candidates_of_rejected, "装配不变式被破坏：歧义候选进入了现状稿"
