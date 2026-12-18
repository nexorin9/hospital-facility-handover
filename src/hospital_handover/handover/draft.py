"""现状稿：把「此刻仍未闭环的设施」装成一张可交差的清单。

每一行＝设施 + 状态 + 生效时刻 + **出处**（原始单据文件名与行号 + 原文引用）。
没有出处的行**不许出现**在稿里——签认人要能当场点回原文才可能签下去。

收录范围：

* ``valid_at ≤ as_of``（该时刻已成立）且 ``invalid_at`` 为空或 ``> as_of``（该时刻仍生效）；
* 状态属于「未闭环 / 已派单 / 处置中 / 已处置」——「已处置」是维修动作做完，
  还没试运行可服务，**仍需交接**；只有「已恢复」「已签认」才不进货；
* 时间待人工确认的记录不进稿，留在待确认区。
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Sequence

from ..models import DRAFT_STATES, Fact, FactResult
from ..facts.relative_time import to_iso_z

#: 现状稿 CSV 的列（与 FactResult 对齐）
DRAFT_COLUMNS = (
    "fact_id",
    "facility_id",
    "facility_label",
    "state",
    "state_label",
    "valid_at",
    "invalid_at",
    "source_ref",
    "row_no",
    "episode_id",
    "quote",
)


def build_draft(facts: Sequence[Fact], as_of: datetime) -> list[FactResult]:
    """装配截至 ``as_of`` 仍生效、且尚未闭环的现状稿。"""
    cutoff = to_iso_z(as_of)
    rows: list[FactResult] = []
    for fact in facts:
        if fact.unresolved_time or not fact.valid_at:
            continue  # 时间待人工确认 → 留在待确认区，不进货
        if fact.valid_at > cutoff:
            continue
        if fact.invalid_at and fact.invalid_at <= cutoff:
            continue  # 该时刻已不成立
        if fact.state not in DRAFT_STATES:
            continue  # 已恢复 / 已签认 → 已闭环
        if not fact.episodes:
            continue  # 无依据的行不许出现在现状稿

        primary = fact.episodes[0]
        rows.append(
            FactResult(
                fact_id=fact.fact_id,
                facility_id=fact.facility_id,
                facility_label=fact.facility_label,
                state=fact.state,
                state_label=fact.state_label,
                valid_at=fact.valid_at,
                invalid_at=fact.invalid_at,
                created_at=fact.created_at,
                expired_at=fact.expired_at,
                source_node_uuid=primary.get("episode_id", ""),
                target_node_uuid=fact.facility_id,
                episodes=fact.episodes,
            )
        )

    # 排序：生效时刻降序；同一时刻按设施主键稳定排列（Python 排序稳定）
    rows.sort(key=lambda row: row.facility_id)
    rows.sort(key=lambda row: row.valid_at or "", reverse=True)
    return rows


def write_draft_csv(rows: Iterable[FactResult], path: str | Path) -> Path:
    """导出现状稿 CSV（列与 FactResult 对齐）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(DRAFT_COLUMNS)
        for row in rows:
            primary = row.primary_episode or {}
            writer.writerow(
                [
                    row.fact_id,
                    row.facility_id,
                    row.facility_label,
                    row.state,
                    row.state_label,
                    row.valid_at or "",
                    row.invalid_at or "",
                    primary.get("source_ref", ""),
                    primary.get("row_no", ""),
                    primary.get("episode_id", ""),
                    primary.get("quote", ""),
                ]
            )
    return target


def write_facts_jsonl(facts: Iterable[Fact], path: str | Path) -> Path:
    """导出事实账（一行一条 JSON），含已作废的旧事实——它们留在账里可回溯。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for fact in facts:
            payload: dict[str, Any] = fact.model_dump()
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return target
