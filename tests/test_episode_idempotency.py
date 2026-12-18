"""episode_id 幂等去重测试（T21）。"""

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

from hospital_handover.ingest.importer import import_episodes, load_manifest
from hospital_handover.models import Episode

SAMPLE = Path(__file__).resolve().parent / "samples" / "duty_log_night.xlsx"


def _episodes():
    from hospital_handover.ingest.file_drop import read_duty_log_xlsx

    eps, _ = read_duty_log_xlsx(SAMPLE)
    return eps


def _count(db_path, table):
    c = sqlite3.connect(db_path)
    n = c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    c.close()
    return n


def test_repeated_import_no_duplicates(tmp_path):
    db = tmp_path / "h.db"
    mf = tmp_path / "manifest.json"
    eps = _episodes()
    m1 = import_episodes(db, eps, batch_ref="B1", manifest_path=mf)
    e1, f1 = _count(db, "episodes"), _count(db, "facts")
    m2 = import_episodes(db, eps, batch_ref="B1", manifest_path=mf, resume=True)
    e2, f2 = _count(db, "episodes"), _count(db, "facts")
    assert e1 == e2 and f1 == f2
    assert m2.skipped >= len(eps) - 1


def test_manifest_records_counts(tmp_path):
    db = tmp_path / "h.db"
    mf = tmp_path / "m.json"
    eps = _episodes()
    m = import_episodes(db, eps, batch_ref="B1", manifest_path=mf)
    loaded = load_manifest(mf)
    assert loaded is not None
    assert loaded.seen == len(eps)
    assert loaded.inserted + loaded.skipped == loaded.seen
    assert mf.exists()


def test_resume_completes_after_partial(tmp_path):
    db = tmp_path / "h.db"
    mf = tmp_path / "m.json"
    eps = _episodes()
    mid = len(eps) // 2
    import_episodes(db, eps[:mid], batch_ref="B", manifest_path=mf)
    import_episodes(db, eps, batch_ref="B", manifest_path=mf, resume=True)
    full = _count(db, "episodes")
    # 一次性导入全量作为对照
    db2 = tmp_path / "h2.db"
    import_episodes(db2, eps, batch_ref="B", manifest_path=tmp_path / "m2.json")
    assert full == _count(db2, "episodes")


def test_fact_unique_key():
    from hospital_handover.facts.store import fact_id_for

    a = fact_id_for("fac", "未闭环", "2026-11-21T22:00:00Z", "e1")
    b = fact_id_for("fac", "未闭环", "2026-11-21T22:00:00Z", "e1")
    c = fact_id_for("fac", "已恢复", "2026-11-21T22:00:00Z", "e1")
    assert a == b and a != c
