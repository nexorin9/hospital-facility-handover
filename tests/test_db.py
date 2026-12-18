"""SQLite 存储层测试（T5）：七表 + FTS5、迁移幂等、审计链只增不改。"""

from __future__ import annotations

import sqlite3

import pytest

from hospital_handover.models import Fact
from hospital_handover.storage import audit
from hospital_handover.storage.db import apply_schema, connect, insert_fact, schema_version


EXPECTED_TABLES = {
    "episodes", "facts", "facilities", "alias_map", "handovers",
    "audit_log", "idempotency", "facts_fts", "facility_edges", "pending_ambiguity",
}


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "h.db")
    yield c
    c.close()


def test_all_tables_created(conn):
    names = {
        r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table')"
        ).fetchall()
    }
    assert EXPECTED_TABLES <= names


def test_fts5_virtual_table(conn):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name='facts_fts' AND type='table'"
    ).fetchone()
    assert row is not None and "fts5" in row[0].lower()


def test_migration_idempotent(tmp_path):
    path = tmp_path / "m.db"
    c1 = connect(path)
    v1 = schema_version(c1)
    apply_schema(c1)
    v2 = schema_version(c1)
    c1.close()
    c2 = connect(path)
    assert v1 == v2 == schema_version(c2)
    c2.close()


def test_insert_fact_replace_not_duplicate(conn):
    fact = Fact(
        fact_id="f1", facility_id="fac", facility_label="东楼男卫", state="未闭环",
        state_label="未闭环", valid_at="2026-11-21T22:00:00Z",
        episodes=[{"episode_id": "e1", "source_ref": "n.xlsx", "row_no": 3, "quote": "停水"}],
    )
    assert insert_fact(conn, fact)
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 1
    fact.state_label = "未闭环（更新）"
    insert_fact(conn, fact)
    assert conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0] == 1
    assert conn.execute("SELECT state_label FROM facts WHERE fact_id='f1'").fetchone()[0] == "未闭环（更新）"


def test_audit_append_only(conn):
    id1 = audit.append_audit(conn, category="fact_source", ref_id="f1", payload={"row_no": 3})
    audit.append_audit(conn, category="model_call", ref_id="f1", payload={"model": "m"})
    before = conn.execute("SELECT payload FROM audit_log WHERE id=?", (id1,)).fetchone()[0]
    audit.append_audit(conn, category="export", ref_id="f1", payload={"n": 1})
    after = conn.execute("SELECT payload FROM audit_log WHERE id=?", (id1,)).fetchone()[0]
    assert before == after  # 既有行未被改写
    rows = audit.audit_for(conn, "f1")
    assert [r["category"] for r in rows] == ["fact_source", "model_call", "export"]
