"""事实层：抽取、有效期计算与出处链。"""

from __future__ import annotations

from .extract import ExtractedFact, extract_from_episode
from .relative_time import parse_reference_time, resolve_relative
from .store import apply_temporal_invalidation, fact_id_for, write_fact

__all__ = [
    "ExtractedFact",
    "apply_temporal_invalidation",
    "extract_from_episode",
    "fact_id_for",
    "parse_reference_time",
    "resolve_relative",
    "write_fact",
]
