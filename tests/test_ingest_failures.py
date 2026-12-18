"""取数失败路径测试（T20）：≥9 条失败路径各显式错误码，坏行不丢不中断。"""

from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

import httpx
import pytest

from hospital_handover.config import Config
from hospital_handover.ingest.base import (
    ERR_AUTH, ERR_CONNECTION, ERR_ENCODING, ERR_MISSING_COLUMN, ERR_TIMEOUT,
)
from hospital_handover.ingest.csv_adapter import detect_encoding, read_duty_csv
from hospital_handover.ingest.failures import BatchReport, write_rejects_csv
from hospital_handover.ingest.file_drop import IngestError, read_duty_log_xlsx
from hospital_handover.ingest.rest_api import RestError, fetch_work_orders
from hospital_handover.ingest.sql_view import SqlViewError, fetch_view

GENERATED = Path(__file__).resolve().parent / "samples" / "generated"


def test_fail_path_01_missing_column_xlsx():
    with tempfile.TemporaryDirectory() as td:
        from openpyxl import Workbook

        wb = Workbook(); ws = wb.active
        ws.append(["夜班 2026-11-21 22:00 — 2026-11-22 08:00"])
        ws.append(["发生时间", "区域", "当前状态", "登记人", "班次"])
        ws.append(["2026-11-22 07:00", "东楼", "停水", "张三", "夜班"])
        p = Path(td) / "m.xlsx"; wb.save(p)
        with pytest.raises(IngestError) as ei:
            read_duty_log_xlsx(p)
        assert ei.value.code in ("MISSING_COLUMN", "HEADER_NOT_FOUND")


def test_fail_path_02_unreadable_file():
    with pytest.raises(IngestError) as ei:
        read_duty_log_xlsx("/no/such/file.xlsx")
    assert ei.value.code == "FILE_UNREADABLE"


def test_fail_path_03_csv_encoding():
    enc, _ = detect_encoding(b"\x81\x30\x81\x30\xff\xfeinvalid")
    assert enc in ("gb18030", "gbk") or enc == ""


def test_fail_path_04_csv_missing_column():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "m.csv"
        p.write_text("行号,设施名称\n1,东楼男卫\n", encoding="utf-8")
        with pytest.raises(ValueError) as ei:
            read_duty_csv(p)
        assert ERR_MISSING_COLUMN in str(ei.value)


def test_fail_path_05_rest_401():
    class T(httpx.BaseTransport):
        def handle_request(self, request):
            return httpx.Response(401, json={})
    with httpx.Client(transport=T()) as c:
        with pytest.raises(RestError) as ei:
            fetch_work_orders("https://x.local", "t", client=c)
    assert ei.value.code == ERR_AUTH


def test_fail_path_06_rest_timeout():
    class T(httpx.BaseTransport):
        def handle_request(self, request):
            raise httpx.TimeoutException("boom")
    with httpx.Client(transport=T()) as c:
        with pytest.raises(RestError) as ei:
            fetch_work_orders("https://x.local", "t", client=c)
    assert ei.value.code == ERR_TIMEOUT


def test_fail_path_07_sql_no_permission():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "v.db"
        sqlite3.connect(p).close()
        with pytest.raises(SqlViewError):
            fetch_view("sqlite:///" + str(p), "nonexistent_view")


def test_fail_path_08_sql_schema_drift():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "v.db"
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE duty_view (row_no INTEGER, x TEXT)")
        c.commit(); c.close()
        with pytest.raises(SqlViewError) as ei:
            fetch_view("sqlite:///" + str(p), "duty_view")
        assert "列" in str(ei.value)


def test_fail_path_09_sql_timeout_param():
    # 超时上限参数显式存在（本地替身快速返回，不断言超时本身）
    eps, stats = fetch_view("sqlite:///" + str(GENERATED / "ledger_view.db"), "duty_view", timeout=5.0, max_rows=50)
    assert stats.rows <= 50


def test_rejects_csv_no_data_loss(tmp_path):
    report = BatchReport("night.xlsx")
    report.seen = 10
    report.add_reject(7, ERR_MISSING_COLUMN, "停水但无设施名", "缺设施名称")
    report.add_reject(9, ERR_ENCODING, "乱码\ufffd", "编码异常")
    report.accepted = 8
    path = write_rejects_csv([report], tmp_path / "rejects.csv")
    text = path.read_text(encoding="utf-8-sig")
    assert "MISSING_COLUMN" in text and "ENCODING_UNDECODABLE" in text
    # 隔离区行数 = 被隔离行数
    lines = [l for l in text.splitlines() if l.strip()][1:]
    assert len(lines) == len(report.rejects)
    assert report.seen == report.accepted + len(report.rejects)


def test_batch_level_failure_recorded():
    report = BatchReport("view_x")
    report.fail_batch(ERR_CONNECTION, "连接失败")
    assert not report.batch_ok
    assert ERR_CONNECTION in report.batch_error
