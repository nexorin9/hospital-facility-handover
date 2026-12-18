"""系统托盘常驻。

桌面常驻小工具的「在后台也在」靠托盘：主窗口关掉后，托盘图标仍在，值班员随时
从托盘拉当班素材、出稿、写回。

本任务只做**托盘壳**（菜单四项 + 状态心跳 + 动作回调），不接业务逻辑；
定时同步与增量入库在后续任务接上。

离屏渲染环境（``QT_QPA_PLATFORM=offscreen``）里系统托盘不可用，
:func:`TrayController.install` 会返回 ``False`` 并记一条日志——界面照常可用，
不因为没有托盘就起不来。
"""

from __future__ import annotations

import logging
from typing import Callable

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon, QWidget

from .icons import load_icon

LOGGER = logging.getLogger(__name__)

#: 托盘菜单四项（文字, 图标名, 动作键）
MENU_ITEMS = (
    ("拉取当班素材", "refresh-cw", "pull"),
    ("生成现状稿", "file-search", "draft"),
    ("写回交接", "send", "writeback"),
    ("退出", "log-out", "quit"),
)


class TrayController(QObject):
    """托盘图标与菜单。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        on_action: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_action = on_action
        self._icon = QSystemTrayIcon(self)
        self._icon.setIcon(load_icon("file-search", 20, "color.brand"))
        self._icon.setToolTip("院区设施状态检索与交接系统")
        self._menu = self._build_menu()
        self._icon.setContextMenu(self._menu)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._on_heartbeat)
        self._heartbeat_cb: Callable[[], None] | None = None
        # 定时同步：与状态心跳分开，心跳只更新文案，同步真正扫 inbox + 拉增量
        self._sync_timer = QTimer(self)
        self._sync_timer.timeout.connect(self._on_sync)
        self._sync_cb: Callable[[], None] | None = None
        self._available = False

    # ── 菜单 ────────────────────────────────────────────────
    def _build_menu(self) -> QMenu:
        menu = QMenu()
        for label, icon_name, action_key in MENU_ITEMS:
            action = QAction(load_icon(icon_name, 16), label, menu)
            action.setData(action_key)
            action.triggered.connect(lambda _checked=False, key=action_key: self._dispatch(key))
            menu.addAction(action)
            if action_key == "writeback":
                menu.addSeparator()
        return menu

    def _dispatch(self, action_key: str) -> None:
        """把菜单动作转给回调；没有回调时只记日志。"""
        LOGGER.info("托盘动作：%s", action_key)
        if self._on_action is not None:
            self._on_action(action_key)

    # ── 安装 ────────────────────────────────────────────────
    def install(self, window: QWidget | None = None) -> bool:
        """把托盘图标挂到系统托盘。

        :return: 托盘是否可用（离屏环境返回 ``False``，调用方据此跳过托盘逻辑）
        """
        if not QSystemTrayIcon.isSystemTrayAvailable():
            LOGGER.info("当前环境无系统托盘（离屏渲染），跳过托盘安装")
            self._available = False
            return False
        self._icon.show()
        self._available = True
        if window is not None:
            window.setWindowIcon(self._icon.icon())
        return True

    @property
    def available(self) -> bool:
        """托盘是否已成功安装。"""
        return self._available

    def menu(self) -> QMenu:
        """托盘菜单（测试与界面回归用）。"""
        return self._menu

    def set_status(self, text: str) -> None:
        """更新托盘 tooltip（状态心跳文案）。"""
        self._icon.setToolTip(text)

    # ── 心跳 ────────────────────────────────────────────────
    def start_heartbeat(self, interval_ms: int = 60_000, callback: Callable[[], None] | None = None) -> None:
        """启动状态心跳（默认每分钟一次）。"""
        self._heartbeat_cb = callback
        self._timer.start(max(int(interval_ms), 1000))

    def stop_heartbeat(self) -> None:
        """停掉心跳。"""
        self._timer.stop()

    def _on_heartbeat(self) -> None:
        if self._heartbeat_cb is not None:
            self._heartbeat_cb()

    # ── 定时同步 ────────────────────────────────────────────
    def start_sync(self, interval_ms: int = 300_000, callback: Callable[[], None] | None = None) -> None:
        """启动定时同步（默认每 5 分钟扫一次 inbox + 拉工单增量）。

        新记录到达即由回调增量更新事实账并作废旧结论——不静默写回，写回必须
        经双方签认后单独触发。
        """
        self._sync_cb = callback
        self._sync_timer.start(max(int(interval_ms), 1000))

    def stop_sync(self) -> None:
        """停掉定时同步。"""
        self._sync_timer.stop()

    def sync_now(self) -> None:
        """立即触发一次同步（托盘「拉取当班素材」与测试共用入口）。"""
        if self._sync_cb is not None:
            self._sync_cb()

    @property
    def sync_active(self) -> bool:
        return self._sync_timer.isActive()

    def _on_sync(self) -> None:
        if self._sync_timer.isActive():
            self.sync_now()
