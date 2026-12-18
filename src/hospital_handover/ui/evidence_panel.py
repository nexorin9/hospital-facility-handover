"""依据面板抽屉（T45）。

「凭什么这么说」必须当场点开看：签认人只有能点回原文，才可能在交接会上真的签下去。
面板显示四件事：

* 原始单据名 + 行号 + 原文引用（来自 ``FactResult.episodes``，不自造原文）；
* 状态三词解释（已处置 ≠ 已恢复 ≠ 已签认，取自 :mod:`facts.state_vocab`）；
* 有效区间与「被哪条推翻」（取自事实的 ``invalid_at`` / ``superseded_by``）；
* 降级提示：规则降级产出的行显式标注「请人工核对」。

纯数据组装抽成 :func:`build_evidence`，测试不依赖 Qt；:class:`EvidencePanel` 只负责
把这份数据渲染成控件（颜色走令牌，不写裸值）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..models import FactResult, STATE_LABELS


@dataclass
class EvidenceBlock:
    """一条依据的可渲染数据（无 Qt 依赖）。"""

    facility_label: str
    state: str
    state_label: str
    state_explanation: str
    source_ref: str
    row_no: str
    quote: str
    episodes: list[dict[str, Any]] = field(default_factory=list)
    valid_at: str = ""
    invalid_at: str = ""
    superseded_by: str = ""
    degraded_notice: str = ""

    @property
    def has_evidence(self) -> bool:
        return bool(self.source_ref and self.quote)

    @property
    def is_degraded(self) -> bool:
        return bool(self.degraded_notice)


#: 状态三词的口径解释（交接语境，不是模型话术）
STATE_EXPLANATIONS = {
    "未闭环": "尚未处置或处置未完成，需在本班交代清楚。",
    "已派单": "已把工单派出去，但维修动作还没开始。",
    "处置中": "维修正在进行，材料/人员到位情况需交代。",
    "已处置": "维修动作做完，但未试运行，不能算可服务——仍须交接。",
    "已恢复": "已试运行确认可用，方可从交接清单移除。",
    "已签认": "交班人与接班人双方签字确认，交接已闭环。",
}


def _format_moment(value: str | None) -> str:
    """``2026-11-22T08:00:00Z`` → ``2026-11-22 08:00``；空值显示破折号。"""
    if not value:
        return "—"
    text = str(value).strip()
    if "T" in text:
        date_part, _, time_part = text.partition("T")
        return f"{date_part} {time_part.rstrip('Z').split('.')[0][:5]}"
    return text


def build_evidence(row: FactResult | None) -> EvidenceBlock:
    """把一行现状稿组装成依据数据；空行返回空块（面板显示未选中提示）。"""
    if row is None:
        return EvidenceBlock(
            facility_label="", state="", state_label="", state_explanation="",
            source_ref="", row_no="", quote="",
        )
    primary = row.primary_episode or {}
    notice = ""
    if getattr(row, "degraded", False):
        notice = str(getattr(row, "degraded_notice", "该行来自规则降级，请人工核对原文。"))
    return EvidenceBlock(
        facility_label=row.facility_label,
        state=row.state,
        state_label=row.state_label or STATE_LABELS.get(row.state, row.state),
        state_explanation=STATE_EXPLANATIONS.get(row.state, "状态口径以原始单据为准。"),
        source_ref=str(primary.get("source_ref", "") or ""),
        row_no=str(primary.get("row_no", "") or ""),
        quote=str(primary.get("quote", "") or ""),
        episodes=list(row.episodes or []),
        valid_at=_format_moment(row.valid_at),
        invalid_at=_format_moment(row.invalid_at),
        superseded_by=str(row.superseded_by) if getattr(row, "superseded_by", None) else "",
        degraded_notice=notice,
    )


def copy_text(block: EvidenceBlock) -> str:
    """一键复制的依据文本：原文引用 + 出处行号（粘进值班本/班组群）。"""
    if not block.has_evidence:
        return ""
    head = f"{block.facility_label}｜{block.state_label}｜依据：{block.source_ref} 第 {block.row_no} 行"
    return f"{head}\n{block.quote}" if block.quote else head


# --------------------------------------------------------------------------- Qt 控件
def _qt():  # 延迟导入，令牌层与非 Qt 测试不需要 Qt
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
    from .theme import set_state
    return Qt, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget, set_state


class EvidencePanel:
    """依据面板的逻辑壳：持有容器与标签，供主屏嵌入抽屉。

    不用 ``QDockWidget`` 是为了离屏渲染可控；面板做成一个 ``QWidget``，由主屏的
    ``QSplitter`` 承载（右侧抽屉），选中行时用 :meth:`set_row` 刷新。
    """

    def __init__(self, parent=None) -> None:
        Qt, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget, set_state = _qt()
        self._Qt = Qt
        self._set_state = set_state
        # 抽屉内容多，套一层滚动区：窄面板 / 矮窗口下原文与降级提示不会被裁掉
        self.widget = QScrollArea(parent)
        self.widget.setObjectName("EvidencePanel")
        self.widget.setWidgetResizable(True)
        self.widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # 别让内容撑起过高的 sizeHint 抢走表格空间（令牌取行高）
        from .theme import token_value
        self.widget.setMinimumHeight(int(token_value("size.row")) * 3)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        self.widget.setWidget(inner)

        self._hint = QLabel("选中左侧任意一行，这里显示原始单据名、行号与原文引用。")
        self._hint.setProperty("state", "empty")
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)

        self._fields: dict[str, QLabel] = {}
        for key, caption in (
            ("source", "原始单据"), ("row", "行号"), ("quote", "原文引用"),
            ("state", "状态口径"), ("valid", "有效区间"), ("overturned", "被哪条推翻"),
        ):
            caption_label = QLabel(caption)
            caption_label.setProperty("role", "caption")
            layout.addWidget(caption_label)
            value = QLabel("—")
            value.setProperty("role", "numeric" if key in ("row", "valid") else "body")
            value.setWordWrap(True)
            layout.addWidget(value)
            self._fields[key] = value

        self._notice = QLabel("")
        self._notice.setProperty("state", "warning")
        self._notice.setWordWrap(True)
        self._notice.setVisible(False)
        layout.addWidget(self._notice)

        self.copy_button = QPushButton("复制依据文本")
        self.copy_button.setEnabled(False)
        layout.addWidget(self.copy_button)
        layout.addStretch(1)

        self._block = build_evidence(None)

    @property
    def block(self) -> EvidenceBlock:
        """当前依据数据（测试与复制用）。"""
        return self._block

    def set_row(self, row: FactResult | None) -> None:
        """选中行变化 → 刷新面板。"""
        self._block = build_evidence(row)
        b = self._block
        if not row:
            self._hint.setText("选中左侧任意一行，这里显示原始单据名、行号与原文引用。")
            self._set_state(self._hint, "empty")
            for value in self._fields.values():
                value.setText("—")
            self._notice.setVisible(False)
            self.copy_button.setEnabled(False)
            return

        self._hint.setText(f"{b.facility_label}｜点开下方原文可当场核对。")
        self._set_state(self._hint, "default")
        self._fields["source"].setText(b.source_ref or "—")
        self._fields["row"].setText(b.row_no or "—")
        self._fields["quote"].setText(b.quote or "—")
        self._fields["state"].setText(f"{b.state_label}：{b.state_explanation}")
        span = b.valid_at
        if b.invalid_at != "—":
            span = f"{b.valid_at} → {b.invalid_at}（已失效）"
        self._fields["valid"].setText(span)
        self._fields["overturned"].setText(b.superseded_by or "—")
        if b.is_degraded:
            self._notice.setText(b.degraded_notice)
            self._notice.setVisible(True)
        else:
            self._notice.setVisible(False)
        self.copy_button.setEnabled(b.has_evidence)

    def copy_to_clipboard(self) -> str:
        """把依据文本写入剪贴板（离屏环境无剪贴板时返回文本，不抛异常）。"""
        text = copy_text(self._block)
        if not text:
            return ""
        try:
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                app.clipboard().setText(text)
        except Exception:  # 离屏/无剪贴板后端：文本仍返回给调用方
            pass
        return text
