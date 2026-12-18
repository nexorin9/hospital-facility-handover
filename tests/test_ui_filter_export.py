"""T48：导出与筛选交互 —— 筛选行数 / 导出 CSV 内容 / 复制依据。"""

from __future__ import annotations

import csv

from hospital_handover import service
from hospital_handover.models import FactResult


def row(i: int, facility: str, state: str, valid: str) -> FactResult:
    return FactResult(
        fact_id=f"f{i}", facility_id=f"F{i}", facility_label=facility,
        state=state, state_label=state, valid_at=valid, created_at=valid,
        source_node_uuid=f"e{i}", target_node_uuid=f"F{i}",
        episodes=[{"source_ref": "night.xlsx", "row_no": i + 1, "quote": f"原文{i}"}],
    )


ROWS = [
    row(0, "东楼男卫", "未闭环", "2026-11-22T07:00:00Z"),
    row(1, "西楼男卫", "处置中", "2026-11-22T03:00:00Z"),
    row(2, "东楼配电间", "已处置", "2026-11-21T23:00:00Z"),
]


def test_filter_by_facility_and_state() -> None:
    """设施 + 状态组合筛选，行数与条件一致。"""
    assert len(service.filter_rows(ROWS, facility="东楼")) == 2
    assert len(service.filter_rows(ROWS, state="未闭环")) == 1
    assert len(service.filter_rows(ROWS, facility="东楼", state="未闭环")) == 1
    assert len(service.filter_rows(ROWS)) == 3


def test_filter_by_time() -> None:
    """时间筛选按生效时刻日期匹配。"""
    assert len(service.filter_rows(ROWS, moment="2026-11-21")) == 1
    assert len(service.filter_rows(ROWS, moment="2026-11-22")) == 2


def test_filter_empty_conditions_keep_all() -> None:
    """空条件不过滤。"""
    assert service.filter_rows(ROWS, facility="", state="", moment="") == ROWS


def test_export_csv_matches_table(tmp_path) -> None:
    """导出的 CSV 行数与内容跟筛选结果一致（含批次与班次）。"""
    filtered = service.filter_rows(ROWS, facility="东楼")
    target = service.export_rows_csv(filtered, tmp_path / "out" / "draft.csv",
                                     batch_ref="2026-11-22", shift_id="夜班")
    with target.open(encoding="utf-8-sig") as fh:
        records = list(csv.reader(fh))
    assert records[0][0] == "批次" and "行号" in records[0]
    assert len(records) - 1 == len(filtered) == 2
    assert records[1][1] == "夜班"
    assert "东楼" in records[1][2]
    assert records[1][7] == "1"  # 依据行号
    assert records[1][8] == "原文0"


def test_export_filename_has_batch_and_shift() -> None:
    """命名规则含批次与班次，脱敏可排序。"""
    name = service.export_filename("2026-11-22", "夜班")
    assert name == "draft-2026-11-22-夜班.csv"
    assert name.startswith("draft-") and name.endswith(".csv")


def test_copy_evidence_text() -> None:
    """单行依据复制文本含 row_no 与 quote。"""
    text = service.evidence_text(ROWS[0])
    assert "第 1 行" in text
    assert "原文0" in text
    assert "东楼男卫" in text
