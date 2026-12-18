"""主屏灰度骨架自检。

覆盖五件事：

* **离屏渲染**：四个状态（满数据 / 空 / 错 / 加载）各产出一张非空 PNG——截图不是
  设计稿，是真控件真 QSS 渲染出来的；
* **七态齐备**：主屏用到的每个交互控件，在 ``theme.qss`` 里都有对应的状态规则
  （默认 / 悬停 / 按下 / 焦点可见 / 禁用；加载 / 空 / 错走动态属性）；
* **无裸值**：骨架源码里没有裸色值、没有 emoji 当图标；
* **表格模型**：列固定为六列、时间与行号走等宽数字、行号右对齐、tooltip 带出处；
* **时间轴几何**：有效区间条、失效刻度、推翻标注三要素都能算出来。
"""

from __future__ import annotations

import os
import re

# 离屏渲染必须在导入 Qt 之前设置平台插件。
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hospital_handover.ui.app import HandoverWindow, STATE_PAGES  # noqa: E402
from hospital_handover.ui.icons import ICON_NAMES, available_icons  # noqa: E402
from hospital_handover.ui.table_model import COLUMNS, StatusTableModel, state_token_key  # noqa: E402
from hospital_handover.ui.theme import QSS_PATH  # noqa: E402
from hospital_handover.ui.timeline import compute_geometry, parse_entries  # noqa: E402
from hospital_handover.ui.tray import MENU_ITEMS  # noqa: E402

PROJECT_ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
UI_DIR = PROJECT_ROOT / "src" / "hospital_handover" / "ui"
SHOT_DIR = PROJECT_ROOT / "docs" / "screenshots" / "_skeleton"

#: 源码里的裸色值（六位或三位 hex）
HEX_RE = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")

#: 骨架阶段的界面模块（逐个查裸值与 emoji）
UI_MODULES = (
    "app.py",
    "table_model.py",
    "timeline.py",
    "tray.py",
    "icons.py",
    "sample_data.py",
)

#: 主屏用到的交互控件 → 必须存在的状态规则
REQUIRED_STATE_RULES = {
    "QPushButton": (
        "QPushButton {",
        "QPushButton:hover",
        "QPushButton:pressed",
        "QPushButton:focus",
        "QPushButton:disabled",
    ),
    "QToolButton": (
        "QToolButton {",
        "QToolButton:hover",
        "QToolButton:pressed",
        "QToolButton:focus",
        "QToolButton:disabled",
    ),
    "QLineEdit": (
        "QLineEdit,",
        "QLineEdit:focus",
        "QLineEdit:disabled",
    ),
    "QComboBox": (
        "QComboBox {",
        "QComboBox:hover",
        "QComboBox:focus",
        "QComboBox:disabled",
    ),
    "QTableView": (
        "QTableView {",
        "QTableView:focus",
        "QTableView::item:hover",
    ),
}

#: 三态的动态属性规则（加载 / 空 / 错）
REQUIRED_DYNAMIC_RULES = (
    'QLabel[state="loading"]',
    'QLabel[state="empty"]',
    'QLabel[state="error"]',
    'QProgressBar[state="loading"]',
)


@pytest.fixture(scope="module")
def app() -> QApplication:
    """整个模块共用一个 QApplication（Qt 不允许多个）。"""
    return QApplication.instance() or QApplication(["skeleton-test"])


@pytest.fixture(scope="module")
def shots() -> list:
    """离屏渲染四态，返回落盘路径。"""
    sys_path_insert = str(PROJECT_ROOT / "tools")
    if sys_path_insert not in os.sys.path:
        os.sys.path.insert(0, sys_path_insert)
    import capture_screens

    return capture_screens.capture_all(1440, 900, SHOT_DIR)


# --------------------------------------------------------------------------- 离屏渲染

def test_capture_produces_four_non_empty_pngs(shots: list) -> None:
    """四态各一张非空 PNG（且是合法 PNG 文件）。"""
    assert len(shots) == 4, "应当渲染主屏 / 空态 / 错态 / 加载态共 4 张"
    for path in shots:
        assert path.exists(), f"截图缺失：{path}"
        assert path.stat().st_size > 2000, f"截图内容过小，可能是空图：{path}"
        assert path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", f"不是合法 PNG：{path}"


def test_shot_filenames_cover_four_states(shots: list) -> None:
    """文件名覆盖四个状态。"""
    names = {path.stem for path in shots}
    assert names == {"main", "empty", "error", "loading"}


# --------------------------------------------------------------------------- 七态与 QSS

def test_every_interactive_control_has_state_rules() -> None:
    """主屏用到的每个交互控件，在 theme.qss 里都有对应的状态规则。"""
    qss = QSS_PATH.read_text(encoding="utf-8")
    for control, rules in REQUIRED_STATE_RULES.items():
        for rule in rules:
            assert rule in qss, f"{control} 缺少状态规则：{rule}"


def test_dynamic_state_rules_present() -> None:
    """加载 / 空 / 错三态的动态属性规则在 QSS 里齐全。"""
    qss = QSS_PATH.read_text(encoding="utf-8")
    for rule in REQUIRED_DYNAMIC_RULES:
        assert rule in qss, f"缺少动态状态规则：{rule}"


def test_widget_classes_used_in_app_have_qss_rules() -> None:
    """app.py 里出现的控件类，QSS 里都有同名选择器。

    布局类（``*Layout``）不参与：布局本身没有外观，不需要 QSS 规则。
    """
    source = (UI_DIR / "app.py").read_text(encoding="utf-8")
    qss = QSS_PATH.read_text(encoding="utf-8")
    used = set(re.findall(r"\b(Q[A-Z][A-Za-z]+)\(", source))
    widgets = {cls for cls in used if not cls.endswith("Layout")}
    assert widgets, "app.py 里应当至少用到一种 Qt 控件"
    missing = sorted(cls for cls in widgets if cls not in qss)
    assert not missing, f"以下控件在 theme.qss 里没有对应规则：{missing}"


# --------------------------------------------------------------------------- 无裸值 / 无 emoji

def test_ui_modules_have_no_bare_colors() -> None:
    """骨架源码里不出现裸色值（颜色只允许在令牌层）。"""
    offenders: list[str] = []
    for name in UI_MODULES:
        text = (UI_DIR / name).read_text(encoding="utf-8")
        hits = HEX_RE.findall(text)
        if hits:
            offenders.append(f"{name}({len(hits)})")
    assert not offenders, f"以下文件出现裸色值：{offenders}"


#: emoji 码点区间（用码点写，不在源码里放 emoji 字面量，免得本文件自己被
#: UI 体检当成「用 emoji 当图标」）
EMOJI_RANGES = ((0x1F300, 0x1FAFF), (0x2600, 0x27BF), (0xFE0F, 0xFE0F))


def _has_emoji(text: str) -> bool:
    """文本里有没有 emoji 码点。"""
    return any(
        low <= ord(char) <= high for char in text for low, high in EMOJI_RANGES
    )


def test_ui_modules_have_no_emoji_icons() -> None:
    """不用 emoji 当图标——图标走本地打包的 SVG。"""
    offenders: list[str] = []
    for name in UI_MODULES:
        text = (UI_DIR / name).read_text(encoding="utf-8")
        if _has_emoji(text):
            offenders.append(name)
    assert not offenders, f"以下文件出现 emoji：{offenders}"


def test_local_svg_icons_present() -> None:
    """图标清单里的 SVG 都在本地打包（不是运行时下载）。"""
    missing = [name for name in ICON_NAMES if name not in available_icons()]
    assert not missing, f"缺少本地 SVG 图标：{missing}"


# --------------------------------------------------------------------------- 表格模型

def test_table_columns_are_fixed() -> None:
    """列固定为：设施 / 状态 / 生效时间 / 失效时间 / 依据行号 / 状态标签。"""
    assert COLUMNS == ("设施", "状态", "生效时间", "失效时间", "依据行号", "状态标签")


def test_model_renders_sample_rows(app: QApplication) -> None:
    """模型行数与样例一致，时间列走等宽数字、行号右对齐。"""
    window = HandoverWindow()
    model = window.model
    assert model.rowCount() == 6
    assert model.columnCount() == len(COLUMNS)

    time_index = model.index(0, 2)
    assert model.data(time_index, Qt.ItemDataRole.DisplayRole) == "2026-11-21 22:00"
    assert model.data(time_index, Qt.ItemDataRole.FontRole) is not None

    row_index = model.index(0, 4)
    assert model.data(row_index, Qt.ItemDataRole.TextAlignmentRole) & int(Qt.AlignmentFlag.AlignRight)

    tooltip = model.data(row_index, Qt.ItemDataRole.ToolTipRole)
    assert "行" in tooltip and "渗水" in tooltip
    window.close()


def test_state_token_keys_cover_handover_states() -> None:
    """状态词 → 语义色令牌键，交接语境下的六个状态都有。"""
    for state in ("未闭环", "已派单", "处置中", "已处置", "已恢复", "已签认"):
        assert state_token_key(state).startswith("color.")


# --------------------------------------------------------------------------- 视图状态

def test_view_states_switch(app: QApplication) -> None:
    """四个视图状态可切换，且状态条文案随状态变。"""
    window = HandoverWindow()
    for state in ("default", "empty", "error", "loading"):
        window.set_view_state(state)
        assert window.view_state == state
        assert window.table_stack.currentIndex() == STATE_PAGES[state]
    with pytest.raises(ValueError):
        window.set_view_state("不存在的状态")
    window.close()


# --------------------------------------------------------------------------- 托盘

def test_tray_menu_has_four_actions(app: QApplication) -> None:
    """托盘菜单四项：拉取当班素材 / 生成现状稿 / 写回交接 / 退出。"""
    window = HandoverWindow()
    menu = window.tray.menu()
    labels = [action.text() for action in menu.actions() if not action.isSeparator()]
    assert labels == ["拉取当班素材", "生成现状稿", "写回交接", "退出"]
    assert [item[2] for item in MENU_ITEMS] == ["pull", "draft", "writeback", "quit"]
    window.close()


# --------------------------------------------------------------------------- 时间轴几何

def test_timeline_geometry_has_bar_invalid_and_superseded() -> None:
    """时间轴算得出：有效区间条、失效刻度、被哪条推翻。"""
    entries = parse_entries(
        [
            {
                "facility_label": "东楼三层男卫生间",
                "state": "未闭环",
                "valid_at": "2026-11-21T22:00:00Z",
                "invalid_at": "2026-11-22T05:20:00Z",
                "superseded_by": "值班日志 night 第 26 行",
            },
            {
                "facility_label": "3F 男卫",
                "state": "处置中",
                "valid_at": "2026-11-22T01:30:00Z",
                "invalid_at": None,
                "superseded_by": None,
            },
        ]
    )
    geometry = compute_geometry(entries, track_left=100.0, track_width=400.0)
    assert len(geometry) == 2

    first, second = geometry
    assert first.bar_left < first.bar_right <= first.track_right
    assert first.invalid_x is not None and first.bar_right == pytest.approx(first.invalid_x)
    assert first.superseded_x == first.invalid_x
    assert second.invalid_x is None and second.superseded_x is None
    assert second.bar_right == pytest.approx(second.track_right)


def test_timeline_unparsable_time_has_no_bar() -> None:
    """时间解析不出的条目不画区间条（不猜时间）。"""
    entries = parse_entries([{"facility_label": "待确认", "state": "未闭环", "valid_at": "昨夜十点"}])
    geometry = compute_geometry(entries, track_left=0.0, track_width=100.0)
    assert geometry, "解析不出时刻也要占一行，只是没有区间条"
    assert geometry[0].invalid_x is None
    assert geometry[0].bar_left == geometry[0].bar_right, "时间待确认的行不该有区间条"
