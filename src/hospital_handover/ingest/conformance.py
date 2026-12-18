"""三路一致性（conformance）测试支撑（T19）。

同一份语料走 SQL 视图 / 文件投递 csv / REST 替身三条路，产出的 Episode 必须
**逐字段相等**（含 episode_id 与 reference_time）。三条路用统一的
``source_kind`` / ``source_ref`` 归一，使 episode_id 可直接对齐。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..models import Episode
from .base import build_episode_silent
from .csv_adapter import read_duty_csv
from .sql_view import fetch_view

UNIFIED_SOURCE_KIND = "duty_log_file"
UNIFIED_SOURCE_REF = "generated.xlsx"


def _rest_episodes(path: Path) -> list[Episode]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [
        build_episode_silent(
            source_kind=UNIFIED_SOURCE_KIND,
            source_ref=UNIFIED_SOURCE_REF,
            row_no=d.get("row_no"),
            occurred_at=d.get("occurred_at"),
            reference_time=d.get("reference_time"),
            raw_text=d["raw_text"],
            payload=d.get("payload") or {},
        )
        for d in data
    ]


def _csv_episodes(path: Path) -> list[Episode]:
    eps, _ = read_duty_csv(path, source_kind=UNIFIED_SOURCE_KIND, source_ref=UNIFIED_SOURCE_REF)
    return eps


def _sql_episodes(path: Path) -> list[Episode]:
    dsn = "sqlite:///" + str(path)
    eps, _ = fetch_view(
        dsn, "duty_view", source_kind=UNIFIED_SOURCE_KIND, source_ref=UNIFIED_SOURCE_REF
    )
    return eps


def episode_dict(episodes: list[Episode]) -> dict[str, dict[str, Any]]:
    return {e.episode_id: e.model_dump() for e in episodes}


def run_conformance(generated_dir: Path) -> dict[str, Any]:
    """跑三路并返回对照结果（供测试断言与 progress 留痕）。"""
    rest = _rest_episodes(generated_dir / "rest_episodes.json")
    csv_eps = _csv_episodes(generated_dir / "duty_log.csv")
    sql_eps = _sql_episodes(generated_dir / "ledger_view.db")

    maps = {
        "rest": episode_dict(rest),
        "csv": episode_dict(csv_eps),
        "sql": episode_dict(sql_eps),
    }
    ids = {k: set(v.keys()) for k, v in maps.items()}
    base_ids = ids["rest"]
    same_id_set = ids["csv"] == base_ids and ids["sql"] == base_ids

    drift: list[str] = []
    for eid in base_ids:
        canonical = maps["rest"][eid]
        for path in ("csv", "sql"):
            if eid in maps[path] and maps[path][eid] != canonical:
                diff_fields = [
                    k for k in canonical if maps[path][eid].get(k) != canonical[k]
                ]
                drift.append(f"{path}:{eid}:{','.join(diff_fields)}")

    return {
        "counts": {k: len(v) for k, v in maps.items()},
        "id_sets_equal": same_id_set,
        "orphan_csv": sorted(ids["csv"] - base_ids)[:5],
        "orphan_sql": sorted(ids["sql"] - base_ids)[:5],
        "drift": drift[:20],
        "drift_count": len(drift),
        "all_equal": same_id_set and not drift,
    }
