"""降级路径与「降级禁写回」闸门（T35）。

模型不可达 → 规则抽取（状态词查表 + 时间正则）+ 关键词匹配 + FTS5 检索；
稿上每行标「抽取降级·请人工逐条核对」。红线：降级稿禁止写回（不产生签认与回执），
状态不被误推进——降级稿是给人核对的草稿，不是可以递出去的事实。
"""

from __future__ import annotations

import sqlite3

from ..facts.extract import extract_from_episode
from ..facts.relative_time import parse_reference_time, resolve_relative, to_iso_z
from ..models import Episode, Fact, HandoverBatch
from ..retrieval.lexical import search as lexical_search

DEGRADED_NOTICE = "抽取降级·请人工逐条核对"
ERR_DEGRADED_WRITEBACK = "E_DEGRADED_WRITEBACK_BLOCKED"


def rule_extract(episodes: list[Episode]) -> list[Fact]:
    """规则降级抽取：复用确定性规则内核（与模型版同形状）。"""
    from ..facts.store import fact_id_for
    from ..models import Fact

    facts = []
    for ep in episodes:
        ext = extract_from_episode(ep)
        if ext is None:
            continue
        facts.append(Fact(
            fact_id=fact_id_for(ext.facility_id, ext.state, ext.valid_at, ext.episode["episode_id"]),
            facility_id=ext.facility_id, facility_label=ext.facility_label,
            state=ext.state, state_label=ext.state_label,
            valid_at=ext.valid_at, unresolved_time=ext.unresolved_time,
            episodes=[ext.episode],
        ))
    return facts


def mark_degraded(rows: list) -> None:
    """给现状稿每行打降级标记（独立属性，不改业务状态）。"""
    for row in rows:
        try:
            row.degraded = True
            row.degraded_notice = DEGRADED_NOTICE
        except AttributeError:
            pass


def assert_writeback_allowed(batch: HandoverBatch) -> None:
    """写回闸门：降级稿禁止写回。不产生签认与回执。"""
    if batch.degraded:
        raise PermissionError(
            f"[{ERR_DEGRADED_WRITEBACK}] {DEGRADED_NOTICE}；降级稿禁止写回"
        )


def degraded_vs_normal_report(degraded_rows: int, normal_rows: int) -> str:
    """降级与正常的对照评估说明（召回下降写进报告）。"""
    drop = (normal_rows - degraded_rows) / normal_rows if normal_rows else 0.0
    return (
        f"降级模式召回 {degraded_rows} 条 vs 正常模式 {normal_rows} 条，"
        f"下降 {drop:.1%}——因此降级稿必须人工逐条核对，禁止直接写回。"
    )
