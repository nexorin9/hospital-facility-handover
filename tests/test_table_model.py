"""T44：表格与 FactResult 绑定 —— 行列对应 / 排序 / 分页 / 空态。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hospital_handover.models import FactResult  # noqa: E402
from hospital_handover.ui.table_model import (  # noqa: E402
    COLUMNS,
    PAGE_SIZE,
    PAGE_THRESHOLD,
    STATE_ORDER,
    StatusTableModel,
)


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication(["table-test"])


def make_row(i: int, *, facility: str = "东楼", state: str = "未闭环",
             valid: str = "2026-11-22T01:00:00Z", row_no: int | None = None) -> FactResult:
    return FactResult(
        fact_id=f"f{i}", facility_id=f"F{i:03d}", facility_label=f"{facility}-{i}",
        state=state, state_label=state, valid_at=valid, created_at=valid,
        source_node_uuid=f"e{i}", target_node_uuid=f"F{i:03d}",
        episodes=[{"source_ref": "duty.xlsx", "row_no": row_no if row_no is not None else i,
                   "quote": f"第{i}行原文"}],
    )


def test_columns_and_empty_state(app: QApplication) -> None:
    """列固定六列；无数据时零行。"""
    model = StatusTableModel([])
    assert model.columnCount() == len(COLUMNS) == 6
    assert model.rowCount() == 0
    assert model.data(model.index(0, 0)) is None


def test_row_column_mapping(app: QApplication) -> None:
    """行数与列对应：每个单元格都从 FactResult 字段取值。"""
    rows = [make_row(0, facility="西楼", state="处置中", valid="2026-11-21T22:00:00Z", row_no=18)]
    model = StatusTableModel(rows)
    assert model.rowCount() == 1
    assert model.data(model.index(0, 0)) == "西楼-0"
    assert model.data(model.index(0, 1)) == "处置中"
    assert model.data(model.index(0, 2)) == "2026-11-21 22:00"
    assert model.data(model.index(0, 4)) == "18"
    assert model.row_at(model.index(0, 0)).fact_id == "f0"
    assert model.row_at(model.index(5, 0)) is None


def test_sort_by_state_uses_handover_order(app: QApplication) -> None:
    """状态列按交接推进顺序排，未闭环在最上。"""
    rows = [
        make_row(0, state="已处置"),
        make_row(1, state="未闭环"),
        make_row(2, state="处置中"),
    ]
    model = StatusTableModel(rows)
    model.sort(1, Qt.SortOrder.AscendingOrder)
    states = [r.state for r in model.rows()]
    assert states == ["未闭环", "处置中", "已处置"]
    assert STATE_ORDER.index("未闭环") == 0


def test_sort_by_time_and_rowno(app: QApplication) -> None:
    """时间列按 ISO 串排序；行号列按数值而非字符串排。"""
    rows = [
        make_row(0, valid="2026-11-22T05:00:00Z", row_no=100),
        make_row(1, valid="2026-11-21T22:00:00Z", row_no=9),
        make_row(2, valid="2026-11-22T01:00:00Z", row_no=20),
    ]
    model = StatusTableModel(rows)
    model.sort(2, Qt.SortOrder.AscendingOrder)
    assert [r.valid_at for r in model.rows()] == sorted(r.valid_at for r in rows)
    model.sort(4, Qt.SortOrder.AscendingOrder)
    assert [r.primary_episode["row_no"] for r in model.rows()] == [9, 20, 100]


def test_pagination_slices_correctly(app: QApplication) -> None:
    """超过 200 行分页，每页 100 行，切片正确。"""
    rows = [make_row(i) for i in range(PAGE_THRESHOLD + 50)]
    model = StatusTableModel(rows)
    assert model.pagination_enabled
    assert model.page_count == 3
    assert model.rowCount() == PAGE_SIZE
    assert model.visible_rows()[0].fact_id == "f0"
    model.set_page(1)
    assert model.current_page == 1
    assert model.rowCount() == PAGE_SIZE
    assert model.visible_rows()[0].fact_id == f"f{PAGE_SIZE}"
    model.set_page(2)
    assert model.rowCount() == 50
    assert model.visible_rows()[-1].fact_id == f"f{PAGE_THRESHOLD + 49}"


def test_pagination_clamps_and_below_threshold(app: QApplication) -> None:
    """页码越界钳制；不足阈值不分页。"""
    model = StatusTableModel([make_row(i) for i in range(250)])
    model.set_page(999)
    assert model.current_page == 2
    model.set_page(-5)
    assert model.current_page == 0
    small = StatusTableModel([make_row(0), make_row(1)])
    assert not small.pagination_enabled
    assert small.page_count == 1
    assert small.rowCount() == 2
