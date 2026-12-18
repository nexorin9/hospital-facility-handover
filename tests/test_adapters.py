"""取数适配器测试（T15 xlsx / T16 csv / T17 REST / T18 SQL）。"""

from __future__ import annotations

import csv
import sqlite3
import tempfile
from pathlib import Path

import httpx
import pytest

from hospital_handover.ingest.base import ERR_AUTH, ERR_TIMEOUT
from hospital_handover.ingest.csv_adapter import detect_encoding, read_duty_csv
from hospital_handover.ingest.file_drop import IngestError, read_duty_log_xlsx
from hospital_handover.ingest.rest_api import (
    RestError, fetch_work_orders, fetch_work_orders_from_config,
)
from hospital_handover.ingest.sql_view import SqlViewError, fetch_view
from hospital_handover.config import Config

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_XLSX = ROOT / "tests" / "samples" / "duty_log_night.xlsx"
GENERATED = ROOT / "tests" / "samples" / "generated"


# ---------- T15 xlsx ----------
def test_xlsx_sample_reads():
    eps, stats = read_duty_log_xlsx(SAMPLE_XLSX)
    assert len(eps) >= 1
    assert stats.rows_seen >= 1
    assert any(e.row_no is not None for e in eps)


def test_xlsx_missing_column():
    with tempfile.TemporaryDirectory() as td:
        from openpyxl import Workbook

        wb = Workbook()
        ws = wb.active
        ws.append(["夜班 2026-11-21 22:00 — 2026-11-22 08:00"])
        ws.append(["发生时间", "区域", "当前状态", "登记人", "班次"])
        ws.append(["2026-11-22 07:00", "东楼", "停水", "张三", "夜班"])
        p = Path(td) / "bad.xlsx"
        wb.save(p)
        with pytest.raises(IngestError) as ei:
            read_duty_log_xlsx(p)
        assert ei.value.code in ("MISSING_COLUMN", "HEADER_NOT_FOUND")


def test_xlsx_merge_and_multishift():
    eps, _ = read_duty_log_xlsx(SAMPLE_XLSX)
    refs = {e.payload.get("shift_name") for e in eps}
    assert any(refs)  # 有班次信息，混排能分班


# ---------- T16 csv ----------
def test_csv_encoding_paths():
    for enc, bom in (("utf-8-sig", True), ("gb18030", False), ("gbk", False)):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "n.csv"
            text = "行号,设施名称,事件与处置情况,当前状态\n1,东楼卫生间渗水,渗水未处理,未闭环\n"
            p.write_bytes(text.encode(enc))
            det, _ = detect_encoding(p.read_bytes())
            eps, _ = read_duty_csv(p)
            assert len(eps) == 1
            assert "渗水" in eps[0].raw_text


def test_csv_rare_char_roundtrip():
    """GB18030 生僻字往返无替换符。"""
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "rare.csv"
        rare = "东楼三层男卫生间渗水（𠮷）"
        text = f"行号,设施名称,事件与处置情况,当前状态\n1,{rare},渗水,未闭环\n"
        try:
            p.write_bytes(text.encode("gb18030"))
        except UnicodeEncodeError:
            pytest.skip("当前 GB18030 编码不含该生僻字")
        eps, _ = read_duty_csv(p)
        assert "\ufffd" not in (eps[0].payload.get("facility_name") or "")


def test_csv_equivalent_to_generated_sql():
    """同一批记录 csv 与 sql Episode 字段相等（经 conformance）。"""
    from hospital_handover.ingest.conformance import run_conformance

    r = run_conformance(GENERATED)
    assert r["all_equal"], r


# ---------- T17 REST ----------
class _MockTransport(httpx.BaseTransport):
    def __init__(self, routes: dict):
        self.routes = routes
        self.calls: list[tuple[str, str, dict]] = []

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.method, str(request.url), dict(request.headers)))
        key = request.url.path
        if key not in self.routes:
            return httpx.Response(404, json={"error": "not found"})
        status, body = self.routes[key]
        if status >= 400:
            return httpx.Response(status, json={"error": "x"})
        if "cursor" in request.url.params:
            return httpx.Response(200, json={"items": body[1:], "next": None})
        return httpx.Response(200, json={"items": body[:1], "next": "p2"})


def test_rest_pagination_and_headers():
    transport = _MockTransport({
        "/api/v1/work-orders": (200, [
            {"work_order_no": "W1", "description": "东楼停水", "status": "已完成", "facility_name": "东楼男卫"},
            {"work_order_no": "W2", "description": "已恢复供水", "status": "已恢复", "facility_name": "东楼男卫"},
        ]),
    })
    with httpx.Client(transport=transport) as client:
        eps, stats = fetch_work_orders("https://itsm.local", "SECRET_TOKEN", client=client)
    assert stats.pages == 2
    assert len(eps) == 2
    assert all("SECRET_TOKEN" not in str(e.payload) for e in eps)
    assert any("Bearer" in h.get("authorization", "") for _, _, h in transport.calls)


def test_rest_status_errors():
    transport = _MockTransport({"/api/v1/work-orders": (401, {})})
    with httpx.Client(transport=transport) as client:
        with pytest.raises(RestError) as ei:
            fetch_work_orders("https://itsm.local", "t", client=client)
    assert ei.value.code == ERR_AUTH


# ---------- T18 SQL ----------
def test_sql_view_readonly():
    eps, stats = fetch_view("sqlite:///" + str(GENERATED / "ledger_view.db"), "duty_view")
    assert len(eps) >= 1
    assert stats.rows >= 1


def test_sql_view_missing_db():
    with pytest.raises(SqlViewError):
        fetch_view("sqlite:////nonexistent/x.db", "duty_view")


def test_sql_view_schema_drift():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "v.db"
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE duty_view (row_no INTEGER, foo TEXT, bar TEXT)")
        c.commit()
        c.close()
        with pytest.raises(SqlViewError):
            fetch_view("sqlite:///" + str(p), "duty_view")


def test_sql_view_alias_columns():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "v.db"
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE duty_view (rn INTEGER, facility TEXT, description TEXT, status TEXT)")
        c.execute("INSERT INTO duty_view VALUES (1,'东楼男卫','停水','未闭环')")
        c.commit()
        c.close()
        eps, _ = fetch_view("sqlite:///" + str(p), "duty_view")
        assert len(eps) == 1 and "停水" in eps[0].raw_text
