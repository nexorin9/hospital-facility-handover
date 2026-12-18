"""本地打包的 Lucide SVG 图标加载。

图标只从 ``assets/icons/*.svg`` 读；SVG 里描边色写 ``currentColor``，装载时用
**令牌里的色值**替换成实色再渲染——这样图标颜色仍然由令牌决定，源码里不出现裸色值，
也不需要把图标做成多套颜色文件。

* 目录缺失或某个图标文件缺失 → 返回空 ``QIcon``（界面照常可用，不抛异常）；
* 渲染缓存按 ``(名称, 尺寸, 色令牌键)`` 记，避免每次重绘都重解析 SVG。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .theme import load_tokens, resolve_tokens

#: 本地打包的图标目录
ICON_DIR = Path(__file__).resolve().parent / "assets" / "icons"

#: 界面用到的图标（与 docs/DESIGN.md「图标清单」一致）
ICON_NAMES = (
    "search",
    "refresh-cw",
    "file-search",
    "send",
    "log-out",
    "circle-alert",
    "loader-circle",
    "circle-check",
    "clock",
    "file-text",
    "chevron-right",
)

#: 图标默认尺寸（与字号阶梯同量级）
DEFAULT_SIZE = 16

#: 渲染缓存
_CACHE: dict[tuple[str, int, str], QIcon] = {}


def icon_path(name: str) -> Path:
    """图标文件路径。"""
    return ICON_DIR / f"{name}.svg"


def available_icons() -> list[str]:
    """本地实际存在的图标名（按 :data:`ICON_NAMES` 的顺序）。"""
    return [name for name in ICON_NAMES if icon_path(name).exists()]


def _token_color(color_key: str) -> str:
    """取一个令牌色值（如 ``color.text-secondary``）。"""
    tokens = resolve_tokens(load_tokens(), "light")
    return str(tokens.get(color_key, tokens["color.text"]))


def load_icon(name: str, size: int = DEFAULT_SIZE, color_key: str = "color.text-secondary") -> QIcon:
    """按名称装载图标。

    :param name: 图标名（``ICON_NAMES`` 之一）
    :param size: 渲染边长（像素）
    :param color_key: 描边色取自哪个令牌键
    :return: 图标；文件缺失或渲染失败时返回空 ``QIcon``
    """
    key = (name, int(size), color_key)
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    path = icon_path(name)
    if not path.exists():
        return QIcon()

    svg = path.read_text(encoding="utf-8").replace("currentColor", _token_color(color_key))
    renderer = QSvgRenderer(svg.encode("utf-8"))
    if not renderer.isValid():
        return QIcon()

    pixmap = QPixmap(QSize(int(size), int(size)))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()

    icon = QIcon(pixmap)
    _CACHE[key] = icon
    return icon


def clear_cache() -> None:
    """清掉渲染缓存（令牌热更新后调用）。"""
    _CACHE.clear()
