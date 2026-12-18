"""T47：七态齐备、焦点可见、reduced-motion 降级、无裸值。"""

from __future__ import annotations

import os
import re
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hospital_handover.ui import theme as theme_mod  # noqa: E402
from hospital_handover.ui.theme import (  # noqa: E402
    MOTION_PLAN,
    UI_STATES,
    motion_duration_ms,
    reduced_motion_enabled,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
UI_DIR = PROJECT_ROOT / "src" / "hospital_handover" / "ui"
QSS = (UI_DIR / "theme.qss").read_text(encoding="utf-8")
HEX_RE = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b")


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication(["states-test"])


def test_ui_states_defined() -> None:
    """七态齐备（含 hover/pressed/focus/disabled 与动态三态）。"""
    for state in ("default", "hover", "pressed", "focus", "disabled", "loading", "empty", "error"):
        assert state in UI_STATES


def test_every_interactive_widget_has_focus_rule() -> None:
    """每个可交互控件都有显式焦点规则（键盘可达）。"""
    for widget in ("QPushButton", "QToolButton", "QLineEdit", "QComboBox",
                   "QTableView", "QCheckBox", "QTabBar::tab", "QMenuBar::item"):
        assert f"{widget}:focus" in QSS, f"{widget} 缺焦点可见规则"


def test_seven_state_rules_present() -> None:
    """默认 / 悬停 / 按下 / 禁用 + 动态三态都在 QSS 里。"""
    for rule in ("QPushButton:hover", "QPushButton:pressed", "QPushButton:disabled",
                 'QLabel[state="loading"]', 'QLabel[state="empty"]', 'QLabel[state="error"]'):
        assert rule in QSS


def test_motion_only_three_places_and_uses_tokens() -> None:
    """动效只用三处，时长取自令牌四档中的三档。"""
    assert set(MOTION_PLAN) == {"button_press", "panel_enter", "view_switch"}
    for name in MOTION_PLAN:
        assert motion_duration_ms(name) in (120, 180, 240, 320)


def test_reduced_motion_disables_duration(monkeypatch) -> None:
    """降级开关下动效时长为 0，但信息不丢失（文案/控件仍在）。"""
    monkeypatch.setenv("HH_REDUCED_MOTION", "1")
    assert reduced_motion_enabled()
    for name in MOTION_PLAN:
        assert motion_duration_ms(name) == 0
    monkeypatch.delenv("HH_REDUCED_MOTION")
    assert not reduced_motion_enabled()
    assert motion_duration_ms("view_switch") == 320


def test_ui_modules_have_no_bare_colors() -> None:
    """界面源码除令牌层外无裸色值（含新增业务模块）。"""
    offenders: list[str] = []
    for path in UI_DIR.glob("*.py"):
        hits = HEX_RE.findall(path.read_text(encoding="utf-8"))
        if hits:
            offenders.append(f"{path.name}({len(hits)})")
    assert not offenders, f"裸色值：{offenders}"


def test_no_emoji_as_icons() -> None:
    """图标走本地 Lucide SVG，不用 emoji 当图标。"""
    ranges = ((0x1F300, 0x1FAFF), (0x2600, 0x27BF), (0xFE0F, 0xFE0F))
    offenders: list[str] = []
    for path in UI_DIR.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        if any(lo <= ord(c) <= hi for c in text for lo, hi in ranges):
            offenders.append(path.name)
    assert not offenders, f"emoji 图标：{offenders}"
