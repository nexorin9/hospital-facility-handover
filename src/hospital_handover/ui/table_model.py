"""现状稿表格模型（``QTableView`` + ``QAbstractTableModel``）。

核查类产品的主界面是表格，所以表格必须是模型驱动而不是 ``QTableWidget`` 逐格塞：
本模块提供 :class:`StatusTableModel`，列固定为

``设施 | 状态 | 生效时间 | 失效时间 | 依据行号 | 状态标签``

* 时间列与依据行号列走**等宽数字**（:func:`hospital_handover.ui.theme.tabular_font`），
  行号右对齐——中后台表格的惯例；
* 状态词同时带文字，不靠颜色单独承载含义；每个状态对应的语义色**令牌键**由
  :func:`state_token_key` 给出（具体取色交给 :class:`~hospital_handover.ui.theme.theme`
  的令牌解析，不在代码里写死色值）；
* 每行的依据列带 tooltip（原始单据 + 行号 + 原文），签认人可以先在表里点回原文；
* 超过 :data:`PAGE_THRESHOLD` 行时按 :data:`PAGE_SIZE` 分页，避免一次铺满几千行；
* :meth:`StatusTableModel.sort` 按列排序（状态按交接推进顺序，不按拼音），排序稳定。
"""

from __future__ import annotations

from typing import Any, Sequence

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QColor

from ..models import FactResult
from .theme import tabular_font, token_value

#: 列标题（顺序即列序）
COLUMNS = ("设施", "状态", "生效时间", "失效时间", "依据行号", "状态标签")

#: 列序 → FactResult 字段
COLUMN_FIELDS = ("facility_label", "state", "valid_at", "invalid_at", "row_no", "state_label")

#: 走等宽数字的列（时间、时刻、行号）
MONO_COLUMNS = (2, 3, 4)

#: 右对齐的列
RIGHT_ALIGNED_COLUMNS = (4,)

#: 状态 → 语义色令牌键（状态同时带文字，颜色只作辅助）
STATE_TOKEN_KEYS = {
    "未闭环": "color.brand",
    "已派单": "color.info",
    "处置中": "color.warning",
    "已处置": "color.info",
    "已恢复": "color.success",
    "已签认": "color.success",
}

#: 状态排序权重：交接推进顺序，未闭环永远排在最上面（值班员第一眼要看的）
STATE_ORDER = ("未闭环", "已派单", "处置中", "已处置", "已恢复", "已签认")

#: 超过多少行开始分页
PAGE_THRESHOLD = 200

#: 每页行数
PAGE_SIZE = 100


def state_token_key(state: str) -> str:
    """状态词对应的语义色令牌键；未知状态回落到中性文字色。"""
    return STATE_TOKEN_KEYS.get(state, "color.text-secondary")


def _format_moment(value: str | None) -> str:
    """``2026-11-22T08:00:00Z`` → ``2026-11-22 08:00``；空值显示破折号。"""
    if not value:
        return "—"
    text = value.strip()
    if "T" in text:
        date_part, _, time_part = text.partition("T")
        time_part = time_part.rstrip("Z")
        time_part = time_part.split(".")[0][:5]
        return f"{date_part} {time_part}"
    return text


def _cell_value(row: FactResult, column: int) -> Any:
    """列的原始值（供排序，保持类型语义）。"""
    if column == 0:
        return row.facility_label
    if column == 1:
        return row.state
    if column in (2, 3):
        return (row.valid_at if column == 2 else row.invalid_at) or ""
    if column == 4:
        primary = row.primary_episode or {}
        value = primary.get("row_no")
        return (0, 0) if value is None else (1, int(value))
    if column == 5:
        return row.state_label
    return ""


def _sort_key(row: FactResult, column: int) -> tuple:
    """排序键：状态列按交接顺序、时间列按 ISO 串（字典序即时序）、行号列按数值。"""
    if column == 1:
        try:
            return (STATE_ORDER.index(row.state),)
        except ValueError:
            return (len(STATE_ORDER), row.state)
    value = _cell_value(row, column)
    if isinstance(value, tuple):  # 行号：(有无, 数值)
        return value
    return (str(value),)


class StatusTableModel(QAbstractTableModel):
    """现状稿行模型（带排序与分页）。"""

    def __init__(
        self,
        rows: Sequence[FactResult] | None = None,
        parent=None,
        *,
        page_size: int = PAGE_SIZE,
        threshold: int = PAGE_THRESHOLD,
    ) -> None:
        super().__init__(parent)
        self._rows: list[FactResult] = list(rows or [])
        self._page = 0
        self._page_size = max(int(page_size), 1)
        self._threshold = max(int(threshold), 0)
        self._sort_column: int | None = None
        self._sort_order: Qt.SortOrder = Qt.SortOrder.AscendingOrder

    # ── 基本结构 ────────────────────────────────────────────
    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.visible_rows())

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> Any:  # noqa: N802
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section] if 0 <= section < len(COLUMNS) else None
        return section + 1

    # ── 数据 ────────────────────────────────────────────────
    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        visible = self.visible_rows()
        if index.row() >= len(visible):
            return None
        row = visible[index.row()]
        column = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            return self._cell_text(row, column)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if column in RIGHT_ALIGNED_COLUMNS:
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            return int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.FontRole:
            if column in MONO_COLUMNS:
                return tabular_font(size=13)
            return None
        if role == Qt.ItemDataRole.ToolTipRole:
            return self._cell_tooltip(row, column)
        if role == Qt.ItemDataRole.ForegroundRole and column in (1, 5):
            # 状态色只作辅助：状态词本身已经写着「未闭环 / 处置中 / 已处置」，
            # 色值取自语义四色令牌（不靠颜色单独承载含义）。
            return QColor(str(token_value(state_token_key(row.state))))
        return None

    def _cell_text(self, row: FactResult, column: int) -> str:
        if column == 0:
            return row.facility_label
        if column == 1:
            return row.state
        if column == 2:
            return _format_moment(row.valid_at)
        if column == 3:
            return _format_moment(row.invalid_at)
        if column == 4:
            primary = row.primary_episode or {}
            row_no = primary.get("row_no")
            return "—" if row_no is None else str(row_no)
        if column == 5:
            return row.state_label
        return ""

    def _cell_tooltip(self, row: FactResult, column: int) -> str:
        primary = row.primary_episode or {}
        if column == 4:
            source_ref = primary.get("source_ref", "")
            row_no = primary.get("row_no", "")
            quote = primary.get("quote", "")
            return f"{source_ref} 第 {row_no} 行\n{quote}" if source_ref else quote
        if column == 0:
            return f"{row.facility_label}（{row.facility_id}）"
        return ""

    # ── 写入 ────────────────────────────────────────────────
    def set_rows(self, rows: Sequence[FactResult]) -> None:
        """整体替换数据（复位模型，行列映射保持稳定，分页回到第一页）。"""
        self.beginResetModel()
        self._rows = list(rows)
        self._page = 0
        if self._sort_column is not None:
            self._apply_sort()
        self.endResetModel()

    def rows(self) -> list[FactResult]:
        """当前全部行（只读副本，跨页）。"""
        return list(self._rows)

    def row_at(self, index: QModelIndex) -> FactResult | None:
        """按可见索引取行；越界返回 ``None``。"""
        visible = self.visible_rows()
        if not index.isValid() or index.row() >= len(visible):
            return None
        return visible[index.row()]

    # ── 排序 ────────────────────────────────────────────────
    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:  # noqa: N802
        """按列排序（覆盖 ``QAbstractTableModel.sort``，供表头点击调用）。"""
        if not 0 <= column < len(COLUMNS):
            return
        self.beginResetModel()
        self._sort_column = column
        self._sort_order = order
        self._apply_sort()
        self._page = 0
        self.endResetModel()

    def _apply_sort(self) -> None:
        if self._sort_column is None:
            return
        reverse = self._sort_order == Qt.SortOrder.DescendingOrder
        self._rows.sort(key=lambda row: _sort_key(row, self._sort_column), reverse=reverse)

    @property
    def sort_column(self) -> int | None:
        return self._sort_column

    def clear_sort(self) -> None:
        """清除排序状态（视图启用排序时 Qt 会自动按第 0 列排一次，骨架默认态需要原始顺序）。"""
        self._sort_column = None

    # ── 分页 ────────────────────────────────────────────────
    @property
    def pagination_enabled(self) -> bool:
        return len(self._rows) > self._threshold

    @property
    def page_count(self) -> int:
        if not self.pagination_enabled:
            return 1
        return max(1, (len(self._rows) + self._page_size - 1) // self._page_size)

    @property
    def current_page(self) -> int:
        return self._page

    def set_page(self, page: int) -> None:
        """切换页码（越界钳制到合法范围）。"""
        target = max(0, min(int(page), self.page_count - 1))
        if target == self._page:
            return
        self.beginResetModel()
        self._page = target
        self.endResetModel()

    def visible_rows(self) -> list[FactResult]:
        """当前页应显示的行：未过阈值时全部，过阈值时切页。"""
        if not self.pagination_enabled:
            return self._rows
        start = self._page * self._page_size
        return self._rows[start:start + self._page_size]
