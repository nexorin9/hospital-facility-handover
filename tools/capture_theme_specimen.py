"""离屏渲染主题样张：真实 Qt 控件 + 真实 ``theme.qss`` → PNG。

用途有两个：

1. **验证令牌真的落到控件上**——QSS 有语法错误、控件类没覆盖到、焦点环看不见，
   渲染一张图就能看出来，不必等到主屏骨架任务才发现；
2. 给 ``docs/screenshots/`` 提供**主题层的实测截图**——这是真实控件的真实渲染，
   不是设计稿；产品主屏截图在后续任务里补。

用法::

    python tools/capture_theme_specimen.py            # 浅色 + 深色各一张
    python tools/capture_theme_specimen.py --width 1024 --height 768
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# 离屏渲染必须在导入 Qt 之前设置平台插件。
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QStatusBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from hospital_handover.ui.theme import apply_theme, tabular_font  # noqa: E402

OUT_DIR = PROJECT_ROOT / "docs" / "screenshots"

#: 样张用的脱敏占位数据（设施名取类目，不写真实院区名）
ROWS = [
    ("东楼三层男卫生间", "未闭环", "2026-11-21 22:00", "值班日志第 18 行"),
    ("3F 男卫", "处置中", "2026-11-22 01:30", "工单 WO-20261122-014"),
    ("南楼二层配电间", "已处置", "2026-11-22 03:10", "工单 WO-20261122-021"),
    ("西楼消防通道", "已恢复", "2026-11-22 05:45", "巡检记录第 7 行"),
]


def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
    """带标题的卡片容器（``QFrame#Card`` 走令牌）。"""
    frame = QFrame()
    frame.setObjectName("Card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(8)
    label = QLabel(title)
    label.setProperty("role", "heading")
    layout.addWidget(label)
    return frame, layout


def build_window(variant: str) -> QMainWindow:
    """搭一张主题样张：按钮七态、输入、表格、标签页、进度条、状态条。"""
    window = QMainWindow()
    window.setWindowTitle(f"院区设施状态检索与交接系统 · 主题样张（{variant}）")
    window.resize(1440, 900)

    central = QWidget()
    root = QVBoxLayout(central)
    root.setContentsMargins(24, 20, 24, 20)
    root.setSpacing(16)

    title = QLabel("院区设施状态检索与交接系统")
    title.setProperty("role", "title")
    root.addWidget(title)

    subtitle = QLabel("令牌落地校验：控件七态、语义四色、焦点环、等宽数字列")
    subtitle.setProperty("role", "caption")
    root.addWidget(subtitle)

    # ── 控件区 ────────────────────────────────────────────────
    controls, controls_layout = _card("控件与状态")
    row1 = QHBoxLayout()
    primary = QPushButton("生成现状稿")
    primary.setProperty("variant", "primary")
    row1.addWidget(primary)

    secondary = QPushButton("拉取当班素材")
    row1.addWidget(secondary)

    danger = QPushButton("写回交接")
    danger.setProperty("variant", "danger")
    row1.addWidget(danger)

    disabled = QPushButton("已签认（不可用）")
    disabled.setEnabled(False)
    row1.addWidget(disabled)

    loading = QPushButton("正在拉取…")
    loading.setEnabled(False)
    loading.setProperty("state", "loading")
    row1.addWidget(loading)
    row1.addStretch(1)
    controls_layout.addLayout(row1)

    row2 = QHBoxLayout()
    ask = QLineEdit()
    ask.setPlaceholderText("现在还有什么没恢复")
    row2.addWidget(ask, 3)

    combo = QComboBox()
    combo.addItems(["未闭环", "处置中", "已处置", "已恢复"])
    row2.addWidget(combo, 1)

    checkbox = QCheckBox("只看上一班遗留")
    row2.addWidget(checkbox)
    controls_layout.addLayout(row2)

    error_line = QLineEdit()
    error_line.setText("东楼三层男卫生间")
    error_line.setProperty("state", "error")
    controls_layout.addWidget(error_line)
    root.addWidget(controls)

    # ── 表格区 ────────────────────────────────────────────────
    table_card, table_layout = _card("现状稿表格（数值列等宽）")
    table = QTableWidget(len(ROWS), 4)
    table.setHorizontalHeaderLabels(["设施", "状态", "生效时间", "依据行号"])
    table.verticalHeader().setVisible(False)
    table.setAlternatingRowColors(True)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    header = table.horizontalHeader()
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    for col in (1, 2, 3):
        header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
    mono = tabular_font(size=13)
    for row, (facility, state, valid_at, source) in enumerate(ROWS):
        table.setItem(row, 0, QTableWidgetItem(facility))
        status = QTableWidgetItem(state)
        status.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        table.setItem(row, 1, status)
        for col, text in ((2, valid_at), (3, source)):
            item = QTableWidgetItem(text)
            item.setFont(mono)
            table.setItem(row, col, item)
    table_layout.addWidget(table)
    root.addWidget(table_card)

    # ── 标签页 + 进度条 ───────────────────────────────────────
    bottom, bottom_layout = _card("状态三态")
    tabs = QTabWidget()
    tabs.addTab(QLabel("现状稿 / 依据 / 待确认"), "现状稿")
    tabs.addTab(QLabel("交接记录与审计包"), "导出")
    bottom_layout.addWidget(tabs)

    empty = QLabel("还没有拉取到当班素材。把值班日志拖进来，或先扫描 inbox/ 目录。")
    empty.setProperty("state", "empty")
    empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
    bottom_layout.addWidget(empty)

    error = QLabel("工单系统取数失败：凭据位 ITSM_API_TOKEN 未配置，请检查 .env 后重试。")
    error.setProperty("state", "error")
    bottom_layout.addWidget(error)

    progress = QProgressBar()
    progress.setValue(42)
    progress.setProperty("state", "loading")
    bottom_layout.addWidget(progress)
    root.addWidget(bottom)

    window.setCentralWidget(central)

    status_bar = QStatusBar()
    status_bar.showMessage("当班锚点 2026-11-22 08:00 · 未闭环 3 条 · 降级：否")
    window.setStatusBar(status_bar)
    return window


def capture(variant: str, width: int, height: int, out_path: Path) -> Path:
    """渲染并落盘一张样张。"""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_theme(app, variant)
    window = build_window(variant)
    window.resize(width, height)
    window.show()
    app.processEvents()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    window.grab().save(str(out_path))
    window.close()
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="离屏渲染主题样张")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--variant", default="light", choices=["light", "dark"])
    args = parser.parse_args(argv)

    suffix = "" if args.variant == "light" else ".dark"
    out = OUT_DIR / f"theme-specimen{suffix}.png"
    path = capture(args.variant, args.width, args.height, out)
    print(f"已生成 {path}（{path.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
