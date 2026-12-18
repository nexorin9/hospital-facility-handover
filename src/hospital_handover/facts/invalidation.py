"""作废判定的纯算子（T7）。

移植源产品 ``graphiti_core/utils/maintenance/edge_operations.py`` 的
``_apply_temporal_invalidation`` 与 ``resolve_edge_contradictions`` 判定语义：

* 较晚 ``valid_at`` 的新事实取代较早者：旧事实写 ``invalid_at = 新.valid_at``、
  ``expired_at = now``、``superseded_by = 新.fact_id``，**不删除**；
* ``valid_at`` 相同（同刻竞争）的两条结论**互不作废**——那是矛盾，交人工裁决；
* ``valid_at`` 为空（时间待确认）不参与比较，仍留在待确认区；
* 时间窗不相交时并存。

本模块只做**纯函数判定**，与 DB 写回解耦，便于与源实现做逐条对照测试。
"""

from __future__ import annotations

from dataclasses import dataclass

from ..models import Fact


@dataclass(frozen=True)
class Invalidation:
    """一条作废决定（待写回旧事实的字段更新）。"""

    old_fact_id: str
    invalid_at: str
    expired_at: str
    superseded_by: str


def decide_invalidation(
    existing: list[Fact], new_fact: Fact, *, now: str
) -> list[Invalidation]:
    """给定同一设施的现有事实与新事实，返回应作废的旧事实列表。

    判定算子与源实现 ``_apply_temporal_invalidation`` 同构：严格 ``<`` 比较，
    同刻不作废，空时刻不参与。
    """
    if not new_fact.valid_at:
        return []
    decisions: list[Invalidation] = []
    for old in existing:
        if old.fact_id == new_fact.fact_id:
            continue
        if old.invalid_at is not None:  # 已失效的不再重复作废
            continue
        if old.valid_at is not None and old.valid_at < new_fact.valid_at:
            decisions.append(
                Invalidation(
                    old_fact_id=old.fact_id,
                    invalid_at=new_fact.valid_at,
                    expired_at=now,
                    superseded_by=new_fact.fact_id,
                )
            )
    return decisions


def source_reference_invalidation(
    existing: list[Fact], new_fact: Fact, *, now: str
) -> list[Invalidation]:
    """源实现判定算子的逐行转写（对照基线）。

    来自 ``GITHUB_CODE_REF.md`` 引用的 ``_apply_temporal_invalidation`` 语义：
    「for each older edge with valid_at strictly earlier, set invalid_at to the
    newer valid_at and expired_at to now」。独立保留此函数只为对照测试守住行为，
    生产路径只用 :func:`decide_invalidation`。
    """
    if new_fact.valid_at is None:
        return []
    result: list[Invalidation] = []
    for candidate in existing:
        if candidate.fact_id == new_fact.fact_id or candidate.invalid_at is not None:
            continue
        if candidate.valid_at is not None and candidate.valid_at < new_fact.valid_at:
            result.append(
                Invalidation(
                    old_fact_id=candidate.fact_id,
                    invalid_at=new_fact.valid_at,
                    expired_at=now,
                    superseded_by=new_fact.fact_id,
                )
            )
    return result


def windows_overlap(a: Fact, b: Fact) -> bool:
    """两条事实的有效窗是否交叠（用于同刻冲突裁决前置判断）。"""
    def start(f: Fact) -> str:
        return f.valid_at or ""

    def end(f: Fact) -> str:
        return f.invalid_at or "9999"

    return start(a) <= end(b) and start(b) <= end(a)
