"""现状稿生成增强（T37）：事实 + 召回 + as_of 过滤 + 装配 + 降级标记。

``handover/draft.py`` 是竖切最小版；本模块在其上接检索层与降级标记，形成完整现状稿。
未签认的未闭环项也必须在稿里（那正是交班要交代的内容），无依据的行不许出现。
"""

from __future__ import annotations

from datetime import datetime

from ..models import FactResult
from ..retrieval.asof import assemble
from ..config import Config


def build_full_draft(
    facts: list,
    as_of: datetime,
    *,
    degraded: bool = False,
    config: Config | None = None,
) -> list[FactResult]:
    """装配带出处的未闭环清单；降级模式给每行加标记。"""
    rows = assemble(facts, as_of)
    if degraded:
        from ..model.fallback import DEGRADED_NOTICE

        for row in rows:
            object.__setattr__(row, "degraded", True)
            object.__setattr__(row, "degraded_notice", DEGRADED_NOTICE)
    return rows


def draft_is_actionable(rows: list[FactResult]) -> bool:
    """现状稿可交接：每行必须有出处（episodes + row_no + quote）。"""
    return all(
        row.episodes
        and any(e.get("source_ref") and e.get("row_no") is not None and e.get("quote")
                for e in row.episodes)
        for row in rows
    )
