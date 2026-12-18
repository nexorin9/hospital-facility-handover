"""交接闭环测试（T37 现状稿 / T38 签认 / T39 写回字段 / T40 幂等回执 / T41 恢复）。"""

from __future__ import annotations

import json

import httpx
import pytest

from hospital_handover.config import Config
from hospital_handover.handover.draft_v2 import build_full_draft, draft_is_actionable
from hospital_handover.handover.idempotent import (
    STATUS_RECEIPTED, get_cached_receipt, state_of, submit_once,
)
from hospital_handover.handover.recovery import (
    config_error_no_retry, enqueue_failed, replay_queue, should_retry,
)
from hospital_handover.handover.signoff import (
    ERR_MISSING_SIGNOFF, ERR_SAME_SIGNER, sign_off, validate_signoff,
)
from hospital_handover.handover.writeback import (
    ERR_NO_RECEIPT, WritebackResult, build_body, idempotency_key, item_key, post_handover,
)
from hospital_handover.models import Fact, FactResult
from hospital_handover.storage.db import connect

NOW = __import__("datetime").datetime(2026, 11, 22, 8, 0, tzinfo=__import__("datetime").timezone.utc)


def make_fact_result(fid="f1", facility="fac1") -> FactResult:
    return FactResult(
        fact_id=fid, facility_id=facility, facility_label="东楼男卫", state="未闭环",
        state_label="未闭环", valid_at="2026-11-21T22:00:00Z", created_at="2026-11-21T22:00:00Z",
        source_node_uuid="e1", target_node_uuid=facility,
        episodes=[{"episode_id": "e1", "source_ref": "night.xlsx", "row_no": 3, "quote": "东楼男卫停水"}],
    )


def make_fact() -> Fact:
    return Fact(fact_id="f1", facility_id="fac1", facility_label="东楼男卫",
                state="未闭环", state_label="未闭环", valid_at="2026-11-21T22:00:00Z",
                created_at="2026-11-21T22:00:00Z",
                episodes=[{"episode_id": "e1", "source_ref": "night.xlsx", "row_no": 3, "quote": "停水"}])


# ---------- T37 ----------
def test_full_draft_actionable():
    rows = build_full_draft([make_fact()], NOW)
    assert len(rows) == 1 and draft_is_actionable(rows)


def test_degraded_mark():
    rows = build_full_draft([make_fact()], NOW, degraded=True)
    assert rows[0].degraded and rows[0].degraded_notice


def test_no_evidence_not_actionable():
    fr = make_fact_result()
    fr.episodes = []
    assert not draft_is_actionable([fr])


# ---------- T38 ----------
def test_signoff_valid():
    r = sign_off([make_fact()], acknowledged_by="张三", received_by="李四")
    assert r.ok and r.record.batch_ref and r.record.fact_ids == ["f1"]
    assert "国卫医发" in r.record.basis


def test_signoff_missing_one():
    ok, code = validate_signoff("张三", "")
    assert not ok and code == ERR_MISSING_SIGNOFF
    r = sign_off([make_fact()], acknowledged_by="张三", received_by="")
    assert not r.ok and r.error_code == ERR_MISSING_SIGNOFF


def test_signoff_same_person():
    ok, code = validate_signoff("张三", "张三")
    assert not ok and code == ERR_SAME_SIGNER
    r = sign_off([make_fact()], acknowledged_by="张三", received_by="张三")
    assert not r.ok and r.error_code == ERR_SAME_SIGNER


# ---------- T39 ----------
def test_writeback_body_fields():
    body = build_body("B1", "2026-11-22", "night", "张三", "李四", [make_fact_result()])
    assert {"batch_ref", "handover_date", "shift_id", "acknowledged_by", "received_by", "items"} <= set(body)
    item = body["items"][0]
    assert {"facility_id", "state", "effective_from", "effective_to", "evidence_refs", "item_key"} <= set(item)
    assert item["evidence_refs"][0]["row_no"] == 3


def test_item_key_and_idempotency_key_stable():
    fr = make_fact_result()
    assert item_key(fr) == item_key(fr)
    k = idempotency_key("2026-11-22", "night", "abc")
    assert k == idempotency_key("2026-11-22", "night", "abc")
    assert k != idempotency_key("2026-11-23", "night", "abc")


def test_writeback_requires_receipt():
    class T(httpx.BaseTransport):
        def handle_request(self, request):
            return httpx.Response(200, json={"ok": True})  # 无回执号

    cfg = Config(hands_on_base_url="https://itsm.local", itsm_api_token="T")
    r = post_handover(cfg, [make_fact_result()], handover_date="2026-11-22", shift_id="night",
                      acknowledged_by="张三", received_by="李四", batch_ref="B1",
                      client=httpx.Client(transport=T()))
    assert not r.ok and r.error_code == ERR_NO_RECEIPT


def test_writeback_success_headers():
    seen = {}

    class T(httpx.BaseTransport):
        def handle_request(self, request):
            seen["headers"] = dict(request.headers)
            return httpx.Response(200, json={"handover_receipt": "RCP-123"})

    cfg = Config(hands_on_base_url="https://itsm.local", itsm_api_token="SECRET")
    r = post_handover(cfg, [make_fact_result()], handover_date="2026-11-22", shift_id="night",
                      acknowledged_by="张三", received_by="李四", batch_ref="B1",
                      client=httpx.Client(transport=T()))
    assert r.ok and r.receipt == "RCP-123"
    assert seen["headers"]["authorization"] == "Bearer SECRET"
    assert "idempotency-key" in seen["headers"]
    assert "SECRET" not in json.dumps(r.request_body)


# ---------- T40 ----------
def test_submit_once_idempotent(tmp_path):
    conn = connect(tmp_path / "h.db")
    calls = []

    def send(facts, ctx):
        calls.append(ctx)
        return WritebackResult(True, "RCP-SAME")

    kw = dict(batch_ref="B1", handover_date="2026-11-22", shift_id="night",
              acknowledged_by="张三", received_by="李四")
    r1 = submit_once(conn, [make_fact_result()], send=send, **kw)
    r2 = submit_once(conn, [make_fact_result()], send=send, **kw)
    assert r1.receipt == r2.receipt == "RCP-SAME"
    assert len(calls) == 1  # 第二次零出站
    assert conn.execute("SELECT COUNT(*) FROM handovers").fetchone()[0] == 1
    assert state_of(conn, "B1") == STATUS_RECEIPTED
    conn.close()


def test_receipt_state_machine(tmp_path):
    conn = connect(tmp_path / "h.db")
    calls = []
    kw = dict(batch_ref="B2", handover_date="2026-11-22", shift_id="night",
              acknowledged_by="张三", received_by="李四")
    submit_once(conn, [make_fact_result()], send=lambda f, c: (calls.append(1) or WritebackResult(False, None, "E_HTTP_500")), **kw)
    assert state_of(conn, "B2") == "failed"
    assert get_cached_receipt(conn, idempotency_key("2026-11-22", "night", __import__("hospital_handover.handover.writeback", fromlist=["batch_hash"]).batch_hash([make_fact_result()]))) is None
    conn.close()


# ---------- T41 ----------
def test_recovery_enqueue_and_replay(tmp_path):
    conn = connect(tmp_path / "h.db")
    from hospital_handover.handover.idempotent import insert_handover, save_receipt, set_status
    from hospital_handover.handover.idempotent import STATUS_QUEUED

    idem = idempotency_key("2026-11-22", "night", "abc")
    insert_handover(conn, batch_ref="B3", handover_date="2026-11-22", shift_id="night",
                    acknowledged_by="张三", received_by="李四", items=[], idem=idem, status=STATUS_QUEUED)
    conn.execute("UPDATE handovers SET last_error='E_HTTP_500' WHERE batch_ref='B3'")
    conn.commit()
    assert should_retry(conn, "B3")
    done = replay_queue(conn, send=lambda f, c: WritebackResult(True, "RCP-3"))
    assert "B3" in done
    assert state_of(conn, "B3") == STATUS_RECEIPTED
    conn.close()


def test_config_error_no_retry():
    assert config_error_no_retry("E_HTTP_401")
    assert config_error_no_retry("E_HTTP_403")
    assert not config_error_no_retry("E_HTTP_500")
