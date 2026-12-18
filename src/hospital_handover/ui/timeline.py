"""自绘状态时间轴：一条设施结论从「生效」到「失效」到「被哪条推翻」。

这不是装饰件——交接会上最常问的一句话是「这条是什么时候算的、后来谁推翻了」。
时间轴把三件事画在一行上：

* **有效区间条**（深青）：从 ``valid_at`` 到 ``invalid_at``；尚未失效的画到轴尾；
* **失效刻度**（危险色竖线）：``invalid_at`` 那一刻，该结论不再成立；
* **推翻标注**（琥珀色文字）：哪一条新记录把它顶掉了——出处写原始单据与行号。

自绘控件拿不到 QSS，所以颜色与尺寸一律经 :func:`hospital_handover.ui.theme.token_value`
取令牌，代码里不出现裸色值。几何计算抽成纯函数 :func:`compute_geometry`，
测试可以直接断言刻度位置，不依赖渲染。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..facts.relative_time import parse_reference_time
from .theme import token_value


@dataclass(frozen=True)
class TimelineRow:
    """时间轴的一行：一条设施结论及其起止。"""

    facility_label: str
    state: str
    valid_at: datetime | None
    invalid_at: datetime | None
    superseded_by: str | None


@dataclass(frozen=True)
class TimelineGeometry:
    """一行的绘制几何（像素坐标，测试可直接断言）。"""

    row_index: int
    bar_left: float
    bar_right: float
    invalid_x: float | None
    superseded_x: float | None
    track_left: float
    track_right: float


def parse_entries(raw: Sequence[dict[str, Any]]) -> list[TimelineRow]:
    """把原始字典解析成时间轴行；时间解析不出的行 ``valid_at`` 为 ``None``。"""
    rows: list[TimelineRow] = []
    for item in raw:
        rows.append(
            TimelineRow(
                facility_label=str(item.get("facility_label", "")),
                state=str(item.get("state", "")),
                valid_at=parse_reference_time(item.get("valid_at")),
                invalid_at=parse_reference_time(item.get("invalid_at")),
                superseded_by=item.get("superseded_by") or None,
            )
        )
    return rows


def compute_geometry(
    rows: Sequence[TimelineRow],
    track_left: float,
    track_width: float,
    reference: datetime | None = None,
) -> list[TimelineGeometry]:
    """算每行的区间条与刻度横坐标。

    时间轴的横轴范围：所有已知 ``valid_at`` 的最早值 → 所有 ``valid_at`` /
    ``invalid_at`` / ``reference`` 的最晚值。范围退化为一点时给一个最小跨度，
    避免除零。
    """
    track_right = track_left + max(track_width, 1.0)
    moments: list[datetime] = []
    for row in rows:
        if row.valid_at:
            moments.append(row.valid_at)
        if row.invalid_at:
            moments.append(row.invalid_at)
    if reference:
        moments.append(reference)
    if not moments:
        # 一条都解析不出时刻：仍然给每一行留位置，但不画区间条（不猜时间）
        return [
            TimelineGeometry(
                row_index=index,
                bar_left=track_left,
                bar_right=track_left,
                invalid_x=None,
                superseded_x=None,
                track_left=track_left,
                track_right=track_right,
            )
            for index, _ in enumerate(rows)
        ]

    start = min(moments)
    end = max(moments)
    span = (end - start).total_seconds() or 1.0

    def to_x(moment: datetime | None) -> float | None:
        if moment is None:
            return None
        ratio = (moment - start).total_seconds() / span
        return track_left + ratio * (track_right - track_left)

    geometry: list[TimelineGeometry] = []
    for index, row in enumerate(rows):
        valid_x = to_x(row.valid_at)
        invalid_x = to_x(row.invalid_at)
        if valid_x is None:
            # 生效时刻待人工确认 → 不画区间条
            bar_left = track_left
            bar_right = track_left
        else:
            bar_left = valid_x
            bar_right = invalid_x if invalid_x is not None else track_right
            if bar_right < bar_left:
                bar_left, bar_right = bar_right, bar_left
        geometry.append(
            TimelineGeometry(
                row_index=index,
                bar_left=bar_left,
                bar_right=bar_right,
                invalid_x=invalid_x,
                superseded_x=invalid_x if row.superseded_by else None,
                track_left=track_left,
                track_right=track_right,
            )
        )
    return geometry


class StateTimeline(QWidget):
    """班次状态时间轴（自绘）。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows: list[TimelineRow] = []
        self._geometry: list[TimelineGeometry] = []
        self._reference: datetime | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(self._row_height() * 2 + self._header_height())

    def _fit_height(self) -> None:
        """按条目数撑开高度（条目多了不该被裁掉）。"""
        self.setMinimumHeight(
            self._row_height() * max(len(self._rows), 1) + self._header_height()
        )

    # ── 令牌取值的便捷封装 ───────────────────────────────────
    def _color(self, token_path: str) -> QColor:
        return QColor(str(token_value(token_path)))

    def _row_height(self) -> float:
        return float(token_value("size.row-compact"))

    def _header_height(self) -> float:
        return float(token_value("size.row"))

    def _label_width(self) -> float:
        return float(token_value("size.sidebar")) * 0.7

    def _annotation_width(self) -> float:
        """右侧「推翻来源」栏宽度——给它留位，长出处才不会被切掉。"""
        return float(token_value("size.sidebar")) * 0.75

    def _bar_height(self) -> float:
        return float(token_value("space.2"))

    # ── 数据 ────────────────────────────────────────────────
    def set_entries(self, raw: Sequence[dict[str, Any]], reference: datetime | None = None) -> None:
        """设置时间轴条目（原始字典或 :class:`TimelineRow`）。"""
        if raw and isinstance(raw[0], TimelineRow):
            self._rows = list(raw)  # type: ignore[arg-type]
        else:
            self._rows = parse_entries(raw)
        self._reference = reference
        self._recompute()
        self._fit_height()
        self.update()

    def entries(self) -> list[TimelineRow]:
        """当前条目。"""
        return list(self._rows)

    def geometry_rows(self) -> list[TimelineGeometry]:
        """当前几何（测试断言用）。"""
        return list(self._geometry)

    def _recompute(self) -> None:
        label_width = self._label_width()
        track_left = label_width + float(token_value("space.4"))
        track_right = max(
            self.width() - self._annotation_width() - float(token_value("space.4")), track_left + 1.0
        )
        self._geometry = compute_geometry(self._rows, track_left, track_right - track_left, self._reference)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._recompute()

    # ── 绘制 ────────────────────────────────────────────────
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        text_color = self._color("color.text-secondary")
        track_color = self._color("color.border")
        brand_color = self._color("color.brand")
        danger_color = self._color("color.danger")
        warning_color = self._color("color.warning")

        header_height = self._header_height()
        row_height = self._row_height()
        bar_height = self._bar_height()

        # 表头：左标题，右时间范围
        painter.setPen(QPen(text_color))
        painter.drawText(
            QRectF(0, 0, self._label_width(), header_height),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            "班次时间轴",
        )
        if self._geometry:
            first = self._geometry[0]
            last = self._geometry[-1]
            painter.drawText(
                QRectF(first.track_left, 0, last.track_right - first.track_left, header_height),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                "有效区间 → 失效刻度 → 推翻来源",
            )

        for row, geometry in zip(self._rows, self._geometry):
            center_y = header_height + geometry.row_index * row_height + row_height / 2
            painter.setPen(QPen(text_color))
            painter.drawText(
                QRectF(0, center_y - row_height / 2, self._label_width(), row_height),
                int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                row.facility_label,
            )

            # 轨道底色
            painter.setPen(QPen(track_color))
            painter.drawLine(
                QPointF(geometry.track_left, center_y), QPointF(geometry.track_right, center_y)
            )

            # 有效区间条（生效时刻待人工确认的条目不画条）
            if geometry.bar_right - geometry.bar_left >= 2.0:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(brand_color)
                painter.drawRoundedRect(
                    QRectF(
                        geometry.bar_left,
                        center_y - bar_height / 2,
                        geometry.bar_right - geometry.bar_left,
                        bar_height,
                    ),
                    bar_height / 2,
                    bar_height / 2,
                )

            # 失效刻度
            if geometry.invalid_x is not None:
                painter.setPen(QPen(danger_color))
                painter.drawLine(
                    QPointF(geometry.invalid_x, center_y - bar_height),
                    QPointF(geometry.invalid_x, center_y + bar_height),
                )

            # 推翻标注（画在右侧固定栏里，右对齐，长出处不被切）
            if geometry.superseded_x is not None:
                painter.setPen(QPen(warning_color))
                painter.drawText(
                    QRectF(
                        geometry.track_right + float(token_value("space.2")),
                        center_y - row_height / 2,
                        max(self.width() - geometry.track_right - float(token_value("space.2")), 10.0),
                        row_height,
                    ),
                    int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                    f"被 {row.superseded_by} 推翻",
                )

        painter.end()
