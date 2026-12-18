"""主屏：院区设施状态检索与交接系统（业务已接入）。

版式按 ``docs/concepts/visual-target.md`` 的视觉目标卡搭：

```
┌─ 标题行 ────────────────────────────────────────────────┐
│ 查询区：口语提问 + 班次锚点 + 主操作「读入素材并出稿」    │
│ 筛选区：设施 / 状态 / 时间 + 导出 CSV                     │
├─ 班次时间轴（自绘）────────────────────────────────────┤
│ 现状稿表格（QTableView）          │ 依据面板（抽屉）      │
│  ├ 满数据 / 空态 / 错态 / 加载态   │ 单据名+行号+原文+三词 │
├─────────────────────────────────────────────────────────┤
│ 签认区：交班人 / 接班人 / 写回拿回执号                     │
│ 状态条：素材 N 条 · 事实 N 条 · 待交接 N 条 │ 模型端点状态 │
└─────────────────────────────────────────────────────────┘
```

业务编排全部走 :mod:`hospital_handover.service`（与 CLI replay 同一条代码路径）：

* 读入 / 定时同步 → :func:`service.absorb_inbox`（幂等增量，旧结论作废但不静默写回）；
* 提问 → :func:`service.query_draft`（意图装配 → 现状稿，每行带出处）；
* 筛选 / 导出 → :func:`service.filter_rows` / :func:`service.export_rows_csv`；
* 签认写回 → :func:`service.submit_handover`（双方签认 → 幂等写回 → 回执号）。

七态：交互态走 ``theme.qss`` 的伪类规则，加载 / 空 / 错三态走动态属性
``[state="loading|empty|error"]``（:func:`hospital_handover.ui.theme.set_state`）。
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QTableView,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import service
from ..config import Config
from ..models import FactResult
from .evidence_panel import EvidencePanel
from .icons import load_icon
from .sample_data import sample_rows, sample_timeline_entries
from .table_model import StatusTableModel
from .theme import set_state, tabular_font, token_value
from .timeline import StateTimeline
from .tray import TrayController

LOGGER = logging.getLogger(__name__)

#: 视图状态 → 堆叠页序号
STATE_PAGES = {"default": 0, "empty": 1, "error": 2, "loading": 3}

#: 各视图状态下状态条的口径（骨架基线文案，业务态由 _status_line 覆盖）
STATUS_TEXT = {
    "default": "素材 6 条 · 事实 46 条 · 待交接 6 条",
    "empty": "素材 0 条 · 事实 0 条 · 待交接 0 条",
    "error": "素材 0 条 · 事实 0 条 · 待交接 0 条",
    "loading": "正在拉取当班素材…",
}

#: 错态三类原因（区分取数失败 / 模型不可达 / 写回失败，不能只说「出错了」）
ERROR_TEXT = {
    "fetch": "工单系统取数失败：凭据位 ITSM_API_TOKEN 未配置，请检查 .env 后重试。",
    "model": "模型端点不可达：已按规则降级出稿，每行标注「请人工核对」，可继续但需逐条确认。",
    "writeback": "写回失败：未拿到回执号，交接记录仍在本地待处理队列，修正凭据后可重试。",
}


def _card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    """带标题的卡片容器（``QFrame#Card`` 走令牌）。"""
    frame = QFrame()
    frame.setObjectName("Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(8)
    if title:
        label = QLabel(title)
        label.setProperty("role", "heading")
        layout.addWidget(label)
    return frame, layout


def _icon_pixmap(name: str) -> QPixmap:
    """按令牌里的字号取图标尺寸（图标不写死像素）。"""
    size = int(token_value("font.size.xl"))
    return load_icon(name, size, "color.text-secondary").pixmap(size, size)


def _anchor_datetime(index: int) -> datetime:
    """班次锚点下拉 → 绝对时刻（演示锚点固定，生产走班次配置）。"""
    anchors = (
        datetime.now(timezone.utc).replace(microsecond=0),  # 截至此刻
        datetime(2026, 11, 22, 8, 0, tzinfo=timezone.utc),   # 本班交班 08:00
        datetime(2026, 11, 21, 20, 0, tzinfo=timezone.utc),  # 昨夜 20:00 交班
    )
    return anchors[max(0, min(int(index), len(anchors) - 1))]


class HandoverWindow(QMainWindow):
    """院区设施状态检索与交接系统 · 主屏（业务已接入）。"""

    #: 状态切换时发出（界面回归与托盘联动用）
    view_state_changed = Signal(str)
    #: 出稿完成时发出，携带行数（界面回归逐步断言用）
    draft_ready = Signal(int)
    #: 写回拿到回执号时发出（界面回归终点断言用）
    receipt_ready = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        db_path: str | None = None,
        inbox: str | None = None,
        config: Config | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("院区设施状态检索与交接系统")
        self.resize(1440, 900)

        self._config = config or Config.from_env()
        self._db_path = db_path or self._config.db_path
        self._inbox = inbox or self._config.hands_on_inbox
        self._seen_files: set[str] = set()
        self._rows: list[FactResult] = []       # 当前提问的全量出稿行
        self._filtered: list[FactResult] = []   # 筛选后的行（表格数据源）
        self._shift_id = "夜班"
        self._handover_date = "2026-11-22"
        self._receipt: str | None = None
        self._writeback_send = None  # 测试可注入本地协议替身

        self._model = StatusTableModel(sample_rows(), self)
        self._view_state = "default"
        self._evidence = EvidencePanel(self)  # 业务依据抽屉（替代骨架占位标签）
        self._evidence_labels = self._evidence_fields_compat()

        self._build_ui()
        self._wire_signals()
        self.tray = TrayController(self, on_action=self._on_tray_action)
        self.tray.install(self)
        self.set_view_state("default")

    def _evidence_fields_compat(self) -> dict[str, QLabel]:
        """保留骨架期的字段名，供既有测试与状态切换引用（指向抽屉内部标签）。"""
        return {
            "source": self._evidence._fields["source"],
            "row": self._evidence._fields["row"],
            "quote": self._evidence._fields["quote"],
        }

    # ── 搭界面 ──────────────────────────────────────────────
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        title = QLabel("院区设施状态检索与交接系统")
        title.setProperty("role", "title")
        root.addWidget(title)

        subtitle = QLabel("问一句「现在还有什么没恢复」→ 逐条带出处的现状稿 → 双方签认写回")
        subtitle.setProperty("role", "caption")
        root.addWidget(subtitle)

        root.addWidget(self._build_query_card())
        root.addWidget(self._build_filter_card())
        root.addWidget(self._build_timeline_card())
        root.addWidget(self._build_content_area(), 1)
        root.addWidget(self._build_signoff_card())

        self.setCentralWidget(central)

        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._model_hint = QLabel("模型端点：未配置（将走规则降级）")
        self._model_hint.setProperty("role", "caption")
        self._status_bar.addPermanentWidget(self._model_hint)

    def _build_query_card(self) -> QFrame:
        """查询区：一句话提问 + 班次锚点 + 主操作。"""
        card, layout = _card()
        row = QHBoxLayout()
        row.setSpacing(8)

        self.ask_input = QLineEdit()
        self.ask_input.setPlaceholderText("现在还有什么没恢复？")
        self.ask_input.setClearButtonEnabled(True)
        row.addWidget(self.ask_input, 3)

        self.anchor_combo = QComboBox()
        for item in ("截至此刻", "本班交班 08:00", "昨夜 20:00 交班"):
            self.anchor_combo.addItem(item)
        row.addWidget(self.anchor_combo, 1)

        self.refresh_button = QToolButton()
        self.refresh_button.setIcon(load_icon("refresh-cw", 16, "color.text-secondary"))
        self.refresh_button.setToolTip("拉取当班素材")
        row.addWidget(self.refresh_button)

        self.primary_button = QPushButton("读入素材并出稿")
        self.primary_button.setIcon(load_icon("file-search", 16, "color.on-brand"))
        self.primary_button.setProperty("variant", "primary")
        row.addWidget(self.primary_button)

        layout.addLayout(row)
        return card

    def _build_filter_card(self) -> QFrame:
        """筛选区：设施 / 状态 / 时间三组筛选 + 导出 CSV。"""
        card, layout = _card("筛选现状稿")
        row = QHBoxLayout()
        row.setSpacing(8)

        self.filter_facility = QLineEdit()
        self.filter_facility.setPlaceholderText("设施名（如 东楼 / 3F 男卫）")
        row.addWidget(self.filter_facility, 2)

        self.filter_state = QComboBox()
        self.filter_state.addItem("全部状态")
        for state in ("未闭环", "已派单", "处置中", "已处置", "已恢复", "已签认"):
            self.filter_state.addItem(state)
        row.addWidget(self.filter_state, 1)

        self.filter_moment = QLineEdit()
        self.filter_moment.setPlaceholderText("生效日期（如 2026-11-22）")
        row.addWidget(self.filter_moment, 2)

        self.export_button = QPushButton("导出 CSV")
        self.export_button.setIcon(load_icon("file-text", 16, "color.text"))
        row.addWidget(self.export_button)

        layout.addLayout(row)
        return card

    def _build_timeline_card(self) -> QFrame:
        """班次时间轴卡片。"""
        card, layout = _card()
        self.timeline = StateTimeline()
        self.timeline.set_entries(sample_timeline_entries())
        layout.addWidget(self.timeline)
        return card

    def _build_content_area(self) -> QSplitter:
        """左表格、右依据面板；表格区承载满数据 / 空 / 错 / 加载四态。"""
        splitter = QSplitter(Qt.Orientation.Horizontal)

        table_card, table_layout = _card()
        self.table_stack = QStackedWidget()
        self.table_stack.addWidget(self._build_table_page())
        self.table_stack.addWidget(self._build_empty_page())
        self.table_stack.addWidget(self._build_error_page())
        self.table_stack.addWidget(self._build_loading_page())
        table_layout.addWidget(self.table_stack)
        splitter.addWidget(table_card)

        evidence_card, evidence_layout = _card("依据（点开原文当场核对）")
        evidence_layout.addWidget(self._evidence.widget)
        splitter.addWidget(evidence_card)

        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([880, 320])
        return splitter

    def _build_table_page(self) -> QWidget:
        """满数据页：现状稿表格 + 分页条。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        self.stat_label = QLabel("截至 2026-11-22 08:00 · 待交接 6 条 · 另有 1 条时间待人工确认")
        self.stat_label.setProperty("role", "caption")
        layout.addWidget(self.stat_label)

        self.table = QTableView()
        self.table.setModel(self._model)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(int(token_value("size.row")))
        self.table.setSortingEnabled(True)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        for column in (2, 3, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        header.setHighlightSections(False)
        header.setFont(tabular_font(size=12))

        layout.addWidget(self.table)

        pager = QHBoxLayout()
        self.prev_page = QPushButton("上一页")
        self.next_page = QPushButton("下一页")
        self.page_label = QLabel("第 1 / 1 页")
        self.page_label.setProperty("role", "caption")
        pager.addStretch(1)
        pager.addWidget(self.prev_page)
        pager.addWidget(self.page_label)
        pager.addWidget(self.next_page)
        pager.addStretch(1)
        layout.addLayout(pager)
        self._refresh_pager()
        return page

    def _build_empty_page(self) -> QWidget:
        """空态：说明 + 下一步动作（不是一句「无数据」）。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        layout.addStretch(1)

        icon = QLabel()
        icon.setPixmap(_icon_pixmap("file-text"))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)

        title = QLabel("本班素材还没读入")
        title.setProperty("role", "heading")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        hint = QLabel("把值班日志拖进窗口，或扫描 inbox/ 目录；也可以在上方提问后点「读入素材并出稿」。")
        hint.setProperty("state", "empty")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.empty_read_inbox = QPushButton("读入 inbox/ 文件")
        self.empty_read_inbox.setIcon(load_icon("file-search", 16, "color.text"))
        actions.addWidget(self.empty_read_inbox)
        self.empty_pull = QPushButton("拉取工单增量")
        self.empty_pull.setIcon(load_icon("refresh-cw", 16, "color.text"))
        actions.addWidget(self.empty_pull)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addStretch(1)
        return page

    def _build_error_page(self) -> QWidget:
        """错态：说清哪一环失败、为什么、下一步做什么。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        layout.addStretch(1)

        icon = QLabel()
        icon.setPixmap(_icon_pixmap("circle-alert"))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)

        title = QLabel("取数失败")
        title.setProperty("role", "heading")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        self.error_reason = QLabel(ERROR_TEXT["fetch"])
        self.error_reason.setProperty("state", "error")
        self.error_reason.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error_reason.setWordWrap(True)
        layout.addWidget(self.error_reason)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.error_why = QPushButton("查看原因")
        actions.addWidget(self.error_why)
        self.error_retry = QPushButton("重试")
        self.error_retry.setIcon(load_icon("refresh-cw", 16, "color.text"))
        actions.addWidget(self.error_retry)
        actions.addStretch(1)
        layout.addLayout(actions)
        layout.addStretch(1)
        return page

    def _build_loading_page(self) -> QWidget:
        """加载态：说明正在做什么，不用笼统转圈。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(8)
        layout.addStretch(1)

        icon = QLabel()
        icon.setPixmap(_icon_pixmap("loader-circle"))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)

        self.loading_title = QLabel("正在拉取当班素材…")
        self.loading_title.setProperty("state", "loading")
        self.loading_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.loading_title)

        self.loading_detail = QLabel("已读 12 / 40 行 · 来源：值班日志 night")
        self.loading_detail.setProperty("role", "caption")
        self.loading_detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.loading_detail)

        progress = QProgressBar()
        progress.setRange(0, 0)  # 不确定进度
        progress.setTextVisible(False)
        progress.setProperty("state", "loading")
        layout.addWidget(progress)
        layout.addStretch(1)
        return page

    def _build_signoff_card(self) -> QFrame:
        """签认区：交班人 / 接班人 / 写回拿回执号（两人不同才可写回）。"""
        card, layout = _card("双方签认与写回")
        row = QHBoxLayout()
        row.setSpacing(8)

        self.ack_input = QLineEdit()
        self.ack_input.setPlaceholderText("交班人")
        row.addWidget(self.ack_input, 1)

        self.recv_input = QLineEdit()
        self.recv_input.setPlaceholderText("接班人")
        row.addWidget(self.recv_input, 1)

        self.writeback_button = QPushButton("签认并写回")
        self.writeback_button.setIcon(load_icon("send", 16, "color.on-brand"))
        self.writeback_button.setProperty("variant", "primary")
        row.addWidget(self.writeback_button)

        self.receipt_label = QLabel("回执号：—")
        self.receipt_label.setProperty("role", "numeric")
        row.addWidget(self.receipt_label, 2)

        layout.addLayout(row)
        return card

    # ── 信号接线 ────────────────────────────────────────────
    def _wire_signals(self) -> None:
        self.primary_button.clicked.connect(self.on_read_and_draft)
        self.ask_input.returnPressed.connect(self.on_read_and_draft)
        self.refresh_button.clicked.connect(self.on_sync)
        self.empty_read_inbox.clicked.connect(self.on_sync)
        self.empty_pull.clicked.connect(self.on_sync)
        self.error_retry.clicked.connect(self.on_sync)
        self.error_why.clicked.connect(self.on_show_error_reason)
        self.writeback_button.clicked.connect(self.on_writeback)
        self.export_button.clicked.connect(self.on_export)
        self.prev_page.clicked.connect(lambda: self._model.set_page(self._model.current_page - 1))
        self.next_page.clicked.connect(lambda: self._model.set_page(self._model.current_page + 1))
        self._model.modelReset.connect(self._refresh_pager)
        for widget in (self.filter_facility, self.filter_state, self.filter_moment):
            if isinstance(widget, QLineEdit):
                widget.textChanged.connect(self._apply_filters)
            else:
                widget.currentIndexChanged.connect(self._apply_filters)
        self._evidence.copy_button.clicked.connect(self._evidence.copy_to_clipboard)
        self.table.selectionModel().selectionChanged.connect(self._on_selection_changed)
        self.setAcceptDrops(True)  # 拖入 inbox/ 文件触发增量吸收

    # ── 视图状态 ────────────────────────────────────────────
    def set_view_state(self, state: str) -> None:
        """切换视图状态：``default`` / ``empty`` / ``error`` / ``loading``。"""
        if state not in STATE_PAGES:
            raise ValueError(f"未知视图状态：{state}（允许：{sorted(STATE_PAGES)}）")
        self._view_state = state
        self.table_stack.setCurrentIndex(STATE_PAGES[state])
        self._status_bar.showMessage(self._status_line(state))

        hint = self._evidence._hint
        if state == "error":
            hint.setText("依据暂不可用：取数失败，修正凭据后重试。")
            set_state(hint, "error")
        elif state == "loading":
            hint.setText("依据加载中…")
            set_state(hint, "loading")
        else:
            hint.setText("选中左侧任意一行，这里显示原始单据名、行号与原文引用。")
            set_state(hint, "empty")

        # 骨架基线：默认态展示样例行；业务态由 _show_rows 覆盖。
        if state == "default" and not self._rows:
            self._model.clear_sort()  # Qt 启用排序时会自动按第 0 列排一次，骨架默认态要原始顺序
            self._model.set_rows(sample_rows())
        elif state != "default":
            self._model.set_rows([])
        self.view_state_changed.emit(state)

    def _status_line(self, state: str) -> str:
        if state == "default" and self._rows:
            pending = sum(1 for r in self._rows if r.state in ("未闭环", "已派单", "处置中", "已处置"))
            return f"待交接 {pending} 条 · 当前显示 {len(self._filtered)} 条 · 事实账已同步"
        return STATUS_TEXT[state]

    @property
    def view_state(self) -> str:
        """当前视图状态。"""
        return self._view_state

    @property
    def model(self) -> StatusTableModel:
        """现状稿表格模型。"""
        return self._model

    @property
    def evidence(self) -> EvidencePanel:
        """依据面板。"""
        return self._evidence

    # ── 业务动作 ────────────────────────────────────────────
    def on_read_and_draft(self) -> None:
        """读入素材 → 按提问出稿（主按钮 / 回车）。"""
        question = self.ask_input.text().strip()
        self.set_view_state("loading")
        self.loading_title.setText("正在读入素材并出稿…")
        self.loading_detail.setText(f"来源：{self._inbox} · 提问：{question or '（默认全院未闭环）'}")
        try:
            absorb = service.absorb_inbox(self._db_path, self._inbox, seen=self._seen_files)
            self._seen_files.update(absorb.sources)
            if not absorb.succeeded:
                self._fail("fetch", "；".join(absorb.errors))
                return

            as_of = _anchor_datetime(self.anchor_combo.currentIndex())
            degraded = not bool(self._config.llm_base_url)
            result = service.query_draft(self._db_path, question, as_of, degraded=degraded)
            self._show_rows(result.rows)
            self._model_hint.setText(
                "模型端点：规则降级（逐条标注请人工核对）" if degraded else "模型端点：已连接"
            )
        except Exception as exc:  # 取数异常也要落到可见错态，不静默
            LOGGER.exception("读入并出稿失败")
            self._fail("fetch", str(exc))

    def on_sync(self) -> None:
        """定时同步 / 托盘拉取：增量吸收 + 作废旧结论，再刷新当前现状稿。"""
        self.set_view_state("loading")
        self.loading_title.setText("正在拉取当班素材…")
        self.loading_detail.setText(f"扫描 {self._inbox} 下的新文件")
        report = service.absorb_inbox(self._db_path, self._inbox, seen=self._seen_files)
        self._seen_files.update(report.sources)
        if not report.succeeded:
            self._fail("fetch", "；".join(report.errors))
            return
        question = self.ask_input.text().strip()
        as_of = _anchor_datetime(self.anchor_combo.currentIndex())
        result = service.query_draft(self._db_path, question, as_of,
                                     degraded=not bool(self._config.llm_base_url))
        self._show_rows(result.rows)

    def _show_rows(self, rows: list[FactResult]) -> None:
        """把出稿行灌进表格（先筛选，再更新状态与统计）。"""
        self._rows = list(rows)
        self._apply_filters()
        if not self._rows:
            self.set_view_state("empty")
            return
        self._view_state = "default"
        self.table_stack.setCurrentIndex(STATE_PAGES["default"])
        self.stat_label.setText(
            f"截至此刻 · 待交接 {len(self._rows)} 条 · 每行均可点回原始单据行号"
        )
        self._status_bar.showMessage(self._status_line("default"))
        self._evidence.set_row(None)
        self.timeline.set_entries([
            {
                "facility_label": r.facility_label, "state": r.state,
                "valid_at": r.valid_at, "invalid_at": r.invalid_at,
            }
            for r in self._rows[:12]  # 时间轴只画前若干条，避免撑爆高度
        ])
        self.draft_ready.emit(len(self._rows))

    def _apply_filters(self, *_args) -> None:
        """筛选条件变化 → 实时刷新表格（筛选在共享 service 层，CLI 同口径）。"""
        self._filtered = service.filter_rows(
            self._rows,
            facility=self.filter_facility.text().strip(),
            state=self.filter_state.currentText() if self.filter_state.currentIndex() > 0 else "",
            moment=self.filter_moment.text().strip(),
        )
        self._model.set_rows(self._filtered)
        self._refresh_pager()
        if self.filter_facility or self.filter_moment or self.filter_state.currentIndex() > 0:
            self.stat_label.setText(f"筛选后 {len(self._filtered)} / {len(self._rows)} 条")

    def on_export(self) -> None:
        """导出当前筛选结果为 CSV（文件名含批次与班次，路径可复制）。"""
        if not self._filtered:
            self._status_bar.showMessage("当前筛选结果为空，无可导出内容", 5000)
            return
        try:
            name = service.export_filename(self._handover_date, self._shift_id)
            path = Path(self._config.out_dir) / name
            target = service.export_rows_csv(
                self._filtered, path,
                batch_ref=self._handover_date, shift_id=self._shift_id,
            )
            self._status_bar.showMessage(f"已导出 {len(self._filtered)} 行 → {target}", 8000)
        except OSError as exc:
            self._status_bar.showMessage(f"导出失败：{exc}", 8000)

    def on_writeback(self, send=None) -> None:
        """双方签认 → 幂等写回 → 显示回执号。``send`` 可注入本地协议替身。"""
        if not self._filtered:
            self._status_bar.showMessage("现状稿为空，不能写回", 5000)
            return
        outcome = service.submit_handover(
            self._db_path, self._filtered,
            acknowledged_by=self.ack_input.text().strip(),
            received_by=self.recv_input.text().strip(),
            handover_date=self._handover_date, shift_id=self._shift_id,
            config=self._config, send=send or self._writeback_send,
        )
        if not outcome.ok:
            self._fail("writeback", outcome.error_code or "签认或写回失败")
            return
        receipt = outcome.writeback.receipt if outcome.writeback else ""
        self._receipt = receipt
        self.receipt_label.setText(f"回执号：{receipt}")
        self._status_bar.showMessage(f"写回成功，回执号 {receipt}", 8000)
        self.receipt_ready.emit(receipt or "")

    def _fail(self, kind: str, detail: str) -> None:
        """把失败落到可见错态，并给具体原因与重试动作。"""
        self._view_state = "error"
        self.table_stack.setCurrentIndex(STATE_PAGES["error"])
        self.error_reason.setText(f"{ERROR_TEXT.get(kind, ERROR_TEXT['fetch'])}\n{detail}")
        self._status_bar.showMessage(f"失败（{kind}）：{detail}", 10000)
        self.view_state_changed.emit("error")

    def on_show_error_reason(self) -> None:
        """「查看原因」展开可读诊断（凭据位 / 端点 / 重试提示）。"""
        missing = [m for m in ("ITSM_API_TOKEN", "LLM_BASE_URL") if not getattr(
            self._config, {"ITSM_API_TOKEN": "itsm_api_token", "LLM_BASE_URL": "llm_base_url"}[m]
        )]
        tip = "；".join(missing) if missing else "凭据齐全，可点「重试」再次取数"
        self._status_bar.showMessage(f"原因诊断：{tip}", 10000)

    def _refresh_pager(self) -> None:
        """分页条文案与按钮可用态跟着模型走。"""
        if not hasattr(self, "page_label"):
            return
        total = self._model.page_count
        self.page_label.setText(f"第 {self._model.current_page + 1} / {total} 页")
        self.prev_page.setEnabled(self._model.current_page > 0)
        self.next_page.setEnabled(self._model.current_page + 1 < total)

    # ── 交互 ────────────────────────────────────────────────
    def _on_selection_changed(self, *_args) -> None:
        """表格选中行 → 依据面板 + 时间轴刷新。"""
        indexes = self.table.selectionModel().selectedRows()
        row = self._model.row_at(indexes[0]) if indexes else None
        self._evidence.set_row(row)

    def _on_tray_action(self, action_key: str) -> None:
        """托盘动作接到真实业务（不再只切状态）。"""
        if action_key == "pull":
            self.on_sync()
        elif action_key == "draft":
            self.on_read_and_draft()
        elif action_key == "writeback":
            self.on_writeback()
        elif action_key == "quit":
            self.close()

    # ── 拖入素材 ────────────────────────────────────────────
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        """把拖入的 xlsx 记入已见集合并触发吸收（不直接改 DB，走 service）。"""
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls()]
        xlsx = [p for p in paths if p.suffix.lower() == ".xlsx"]
        if not xlsx:
            self._status_bar.showMessage("只接受 .xlsx 值班日志文件", 5000)
            return
        self._seen_files.difference_update({p.name for p in xlsx})
        self._status_bar.showMessage(f"拖入 {len(xlsx)} 个文件，开始增量吸收", 5000)
        self.on_sync()

    @property
    def receipt(self) -> str | None:
        """最近一次写回拿到的回执号（界面回归断言用）。"""
        return self._receipt


def build_window() -> HandoverWindow:
    """搭一个主屏窗口（离屏渲染与界面回归共用）。"""
    return HandoverWindow()
