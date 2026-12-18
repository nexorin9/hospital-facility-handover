"""三路一致性测试（T19）：≥600 条语料三路 Episode 逐字段相等。"""

from __future__ import annotations

import json
from pathlib import Path

from hospital_handover.ingest.conformance import run_conformance

GENERATED = Path(__file__).resolve().parent / "samples" / "generated"


def test_three_way_conformance():
    r = run_conformance(GENERATED)
    assert min(r["counts"].values()) >= 600, r["counts"]
    assert r["id_sets_equal"], f"episode_id 集合不等：{r['orphan_csv'][:2]} / {r['orphan_sql'][:2]}"
    assert r["drift_count"] == 0, r["drift"][:5]
    assert r["all_equal"]


def test_reference_time_three_ways_consistent():
    """班次锚点不因取数形态而漂移。"""
    from hospital_handover.ingest.conformance import _csv_episodes, _rest_episodes, _sql_episodes

    rest = {e.episode_id: e.reference_time for e in _rest_episodes(GENERATED / "rest_episodes.json")}
    csv = {e.episode_id: e.reference_time for e in _csv_episodes(GENERATED / "duty_log.csv")}
    sql = {e.episode_id: e.reference_time for e in _sql_episodes(GENERATED / "ledger_view.db")}
    assert rest == csv == sql


def test_generated_scale_in_assertion():
    meta = json.loads((GENERATED / "corpus_meta.json").read_text(encoding="utf-8"))
    assert meta["records"] >= 600 and meta["facilities"] >= 80 and meta["shifts"] >= 12
