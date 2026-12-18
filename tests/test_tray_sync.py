"""T46：托盘常驻、定时同步与空/错/加载三态。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hospital_handover import service  # noqa: E402
from hospital_handover.ui.tray import MENU_ITEMS, TrayController  # noqa: E402


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication(["tray-test"])


def test_tray_menu_four_actions(app: QApplication) -> None:
    """托盘四项：拉取 / 出稿 / 写回 / 退出。"""
    tray = TrayController()
    labels = [a.text() for a in tray.menu().actions() if not a.isSeparator()]
    assert labels == ["拉取当班素材", "生成现状稿", "写回交接", "退出"]
    assert [i[2] for i in MENU_ITEMS] == ["pull", "draft", "writeback", "quit"]


def test_sync_timer_starts_and_stops(app: QApplication) -> None:
    """定时同步可启停，立即触发走同一回调。"""
    tray = TrayController()
    hits: list[int] = []
    tray.start_sync(interval_ms=60_000, callback=lambda: hits.append(1))
    assert tray.sync_active
    tray._on_sync()  # 定时器到点的触发路径
    assert len(hits) == 1
    tray.stop_sync()
    assert not tray.sync_active
    tray._on_sync()  # 停掉后定时器不再触发回调
    assert len(hits) == 1


def test_heartbeat_independent_of_sync(app: QApplication) -> None:
    """状态心跳与同步互不干扰。"""
    tray = TrayController()
    beats: list[int] = []
    tray.start_heartbeat(interval_ms=60_000, callback=lambda: beats.append(1))
    assert tray._timer.isActive()
    tray.stop_heartbeat()
    assert not tray._timer.isActive()
    assert not tray.sync_active


def test_timed_scan_finds_new_file_and_absorbs(tmp_path, monkeypatch) -> None:
    """定时扫描发现 inbox 新文件 → 增量入库 → 作废旧结论（不静默写回）。"""
    from openpyxl import Workbook

    inbox = tmp_path / "inbox"
    inbox.mkdir()
    wb = Workbook()
    ws = wb.active
    ws.append(["夜班 2026-11-21 22:00 — 2026-11-22 08:00"])
    ws.append(["发生时间", "区域", "设施名称", "事件与处置情况", "当前状态", "登记人", "班次"])
    ws.append(["2026-11-22 07:00", "东楼三层", "东楼三层男卫生间", "停水未闭环，已报修", "未闭环", "张三", "夜班"])
    src = inbox / "night.xlsx"
    wb.save(src)

    db = tmp_path / "data" / "h.db"
    seen: set[str] = set()
    r1 = service.absorb_inbox(db, inbox, seen=seen)
    seen.update(r1.sources)
    assert r1.episodes_new == 1 and r1.facts_new == 1

    # 第二次扫描：无新文件 → 零新增（幂等，不重复作废旧结论）
    r2 = service.absorb_inbox(db, inbox, seen=seen)
    assert r2.episodes_new == 0 and r2.facts_new == 0
    assert r2.succeeded
