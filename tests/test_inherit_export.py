"""签认回流跨班继承（T42）与导出（T43）测试。"""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone

import pytest

from hospital_handover.handover.export import export_audit_package, export_handover_sheet
from hospital_handover.handover.inherit import inherited_draft, refill_episode, signoff_to_episode
from hospital_handover.handover.signoff import sign_off
from hospital_handover.models import Fact
from hospital_handover.storage.db import connect

SIGNOFF = {
    "signed_at": "2026-11-22T08:00:00Z",
    "acknowledged_by": "张三", "received_by": "李四",
    "fact_ids": ["f1"], "batch_ref": "B1",
}


def fact(fid, state, valid_at, *, created_at=None, invalid_at=None) -> Fact:
    return Fact(fact_id=fid, facility_id=fid, facility_label="东楼男卫",
                state=state, state_label=state, valid_at=valid_at,
                invalid_at=invalid_at, created_at=created_at or valid_at,
                episodes=[{"episode_id": "e" + fid, "source_ref": "n.xlsx", "row_no": 1, "quote": "停水"}])


# ---------- T42 ----------
def test_signoff_to_episode_fields():
    ep = signoff_to_episode(SIGNOFF, "RCP-1")
    assert ep.source_kind == "work_order"
    assert ep.reference_time == "2026-11-22T08:00:00Z"
    assert ep.payload["state_raw"] == "已签认"
    assert "RCP-1" in ep.raw_text


def test_refill_episode_idempotent(tmp_path):
    conn = connect(tmp_path / "h.db")
    e1 = refill_episode(conn, SIGNOFF, "RCP-1")
    e2 = refill_episode(conn, SIGNOFF, "RCP-1")
    assert e1.episode_id == e2.episode_id
    assert conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0] == 1
    conn.close()


def test_inherited_draft_with_linger(tmp_path):
    facts = [
        fact("s1", "已签认", "2026-11-21T22:00:00Z", created_at="2026-11-21T23:00:00Z"),
        fact("o1", "未闭环", "2026-11-21T20:00:00Z", created_at="2026-11-21T21:00:00Z"),
        fact("x1", "未闭环", "2026-11-22T09:00:00Z", created_at="2026-11-22T09:00:00Z"),  # 越班
    ]
    result = inherited_draft(facts, "2026-11-22T08:00:00Z", datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc))
    ids = [it["fact_id"] for it in result["items"]]
    assert "s1" in ids and "o1" in ids and "x1" not in ids
    assert all(it["inherited_from_previous"] for it in result["items"])
    assert any("上一班遗留" in it.get("label", "") for it in result["items"])


# ---------- T43 ----------
def test_export_handover_sheet(tmp_path):
    items = [{"facility_label": "东楼男卫", "state_label": "未闭环", "valid_at": "2026-11-21T22:00:00Z",
              "episodes": [{"source_ref": "night.xlsx", "row_no": 3}]}]
    p = export_handover_sheet(tmp_path / "sheet.csv", batch_ref="B1", handover_date="2026-11-22",
                              shift_id="night", acknowledged_by="张三", received_by="李四",
                              signed_at="2026-11-22T08:00:00Z", items=items)
    text = p.read_text(encoding="utf-8-sig")
    assert "张三" in text and "李四" in text and "night" in text
    assert "night.xlsx" in text and "3" in text


def test_export_audit_package_complete(tmp_path):
    conn = connect(tmp_path / "h.db")
    conn.execute("INSERT INTO facts(fact_id, facility_id, facility_label, state, state_label, episodes, created_at) "
                 "VALUES ('f1','fac','东楼男卫','未闭环','未闭环','[]','2026-11-21T22:00:00Z')")
    conn.execute("INSERT INTO handovers(batch_ref, handover_date, shift_id, acknowledged_by, received_by, "
                 "items, receipt, status, idempotency_key, created_at) "
                 "VALUES ('B1','2026-11-22','night','张三','李四','[]','RCP-1','receipted','K','2026-11-22T08:00:00Z')")
    conn.execute("INSERT INTO idempotency(idem_key, receipt, kind, created_at) VALUES ('K','RCP-1','writeback','2026-11-22T08:00:00Z')")
    conn.commit()
    p = export_audit_package(conn, tmp_path / "audit.zip")
    assert p.exists() and p.stat().st_size > 0
    with zipfile.ZipFile(p) as zf:
        assert "audit-chain.json" in zf.namelist()
        data = json.loads(zf.read("audit-chain.json"))
        assert len(data["facts"]) == 1 and len(data["handovers"]) == 1
        assert data["handovers"][0]["receipt"] == "RCP-1"
        assert any(a["category"] == "export" for a in data["audit_log"])
    conn.close()


def test_export_no_credentials(tmp_path):
    conn = connect(tmp_path / "h.db")
    conn.execute("INSERT INTO audit_log(category, ref_id, payload, created_at) "
                 "VALUES ('model_call','f1',?,?)", (json.dumps({"model": "m"}), "2026-11-22T08:00:00Z"))
    conn.commit()
    p = export_audit_package(conn, tmp_path / "a.zip")
    with zipfile.ZipFile(p) as zf:
        text = zf.read("audit-chain.json").decode("utf-8")
    assert "SECRET" not in text and "API_TOKEN" not in text
    conn.close()
