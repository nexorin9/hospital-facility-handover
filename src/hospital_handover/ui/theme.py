"""设计令牌 → ``theme.qss`` 生成器。

令牌真源是 ``design-system/default/tokens.json``（按 ``uis/UI_BASELINE.md`` 改写后的
DTCG 结构）。QSS 不支持 CSS 变量，所以本模块做三件事：

1. 把 DTCG 令牌摊平成 ``color.brand`` / ``font.size.base`` 这样的点号路径，并解析
   ``{color.brand}`` 形式的引用；
2. 用一份只含 ``{{令牌路径}}`` 占位符的模板渲染出 QSS——模板里不出现任何具体色值，
   颜色、字号、间距、圆角全部来自令牌；
3. 落盘 ``theme.qss``（浅色）与 ``theme.dark.qss``（深色），并提供
   :func:`apply_theme` 供界面加载。

**为什么不用 ``.format``**：QSS 自身就是大括号语法，模板只能走 ``{{占位符}}`` +
字符串替换。

**关于 QSS 的三个先天限制**（映射关系记在 ``docs/DESIGN.md``）：

* QSS 无 ``box-shadow``，卡片分层改用 hairline 边框 + surface 层级表达；
* QSS 无 ``font-variant-numeric``，表格数字列用等宽字体（:func:`tabular_font`）
  达到 ``tabular-nums`` 的等宽数字效果；
* QSS 无 ``transition``，动效走 ``QPropertyAnimation``，时长取 ``duration`` 令牌；
  Web 端的 ``prefers-reduced-motion`` 降级在 Qt 侧对应 :func:`reduced_motion_enabled`
  开关（读取 ``HH_REDUCED_MOTION`` 环境变量），动效关闭但信息不丢失。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

#: 项目根（src/hospital_handover/ui/theme.py → 上溯三级）
PROJECT_ROOT = Path(__file__).resolve().parents[3]
#: 令牌真源
TOKENS_JSON = PROJECT_ROOT / "design-system" / "default" / "tokens.json"
#: 生成的 QSS 落盘位置（浅色在 ui/ 下，深色在 ui/dark/ 下，两个文件都叫 theme.qss，
#: 与「令牌层产物」的命名约定一致）
QSS_PATH = Path(__file__).resolve().with_name("theme.qss")
QSS_DARK_PATH = Path(__file__).resolve().parent / "dark" / "theme.qss"
#: CSS 变量导出
TOKENS_CSS = PROJECT_ROOT / "design-system" / "default" / "tokens.css"

VARIANTS = ("light", "dark")

#: 界面状态（QSS 里用动态属性选择器落地，见 :func:`set_state`）
UI_STATES = ("default", "hover", "pressed", "focus", "disabled", "loading", "empty", "error")

#: 动效只用这三处（基线「动效不超过三处」），时长全部取自 duration 令牌
MOTION_PLAN = {
    "button_press": 1,  # 按下位移 1px
    "panel_enter": 3,   # 面板/抽屉进出 240ms
    "view_switch": 4,   # 视图切换 320ms
}


# --------------------------------------------------------------------------- 令牌读取

def load_tokens(path: Path | None = None) -> dict[str, Any]:
    """读取令牌真源文件。"""
    target = Path(path) if path else TOKENS_JSON
    if not target.exists():
        raise FileNotFoundError(f"令牌文件不存在：{target}")
    return json.loads(target.read_text(encoding="utf-8"))


def _flatten(node: Any, prefix: str, out: dict[str, Any]) -> None:
    """把 DTCG 树摊平成点号路径；``$`` 前缀的键（DTCG 元信息）跳过。"""
    if not isinstance(node, dict):
        return
    for key, val in node.items():
        if key.startswith("$"):
            continue
        path = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict) and "$value" in val:
            out[path] = val["$value"]
        elif isinstance(val, dict):
            _flatten(val, path, out)
        else:
            out[path] = val


def _resolve_refs(flat: dict[str, Any]) -> dict[str, Any]:
    """解析 ``{color.brand}`` 形式的引用（可多级）。"""
    resolved: dict[str, Any] = {}
    for key, val in flat.items():
        value = val
        for _ in range(10):
            if isinstance(value, str) and value.startswith("{") and value.endswith("}"):
                ref = value[1:-1]
                if ref not in flat:
                    raise KeyError(f"令牌 {key} 引用了不存在的路径：{ref}")
                value = flat[ref]
                continue
            break
        resolved[key] = value
    return resolved


def resolve_tokens(tokens: dict[str, Any], variant: str = "light") -> dict[str, Any]:
    """摊平并解析令牌，得到 ``light`` / ``dark`` 变体下的点号路径字典。

    ``color`` 组按变体取值：``color.brand`` 在浅色下是深青，在深色下是暗底可读变体。
    其余组（字体、间距、圆角、时长、尺寸）与配色无关，两个变体共用。
    """
    if variant not in VARIANTS:
        raise ValueError(f"未知配色变体：{variant}（可选：{VARIANTS}）")
    flat: dict[str, Any] = {}
    for key, val in tokens.items():
        if key.startswith("$") or key in {"meta", "color"}:
            continue
        _flatten(val, key, flat)
    colors = tokens.get("color", {})
    _flatten(colors.get(variant, {}), "color", flat)
    return _resolve_refs(flat)


def token_keys(tokens: dict[str, Any], variant: str = "light") -> list[str]:
    """列出该变体下全部令牌路径（供文档与一致性测试用）。"""
    return sorted(resolve_tokens(tokens, variant))


def token_value(path: str, variant: str = "light", default: Any = None) -> Any:
    """按点号路径取一个令牌值。

    自绘控件（时间轴等）拿不到 QSS，只能直接读令牌——这个函数就是它们的入口，
    保证界面上不出现写死的色值与尺寸。路径不存在时返回 ``default``；
    ``default`` 也没给则抛 ``KeyError``。
    """
    flat = resolve_tokens(load_tokens(), variant)
    if path in flat:
        return flat[path]
    if default is not None:
        return default
    raise KeyError(f"令牌不存在：{path}（变体 {variant}）")


# --------------------------------------------------------------------------- QSS 模板

QSS_TEMPLATE = """\
/* theme.qss —— 由 src/hospital_handover/ui/theme.py 从 design-system/default/tokens.json 生成。
   变体：{{variant}}。请勿手改：改令牌后重跑 `python -m hospital_handover.ui.theme --write`。
   颜色、字号、间距、圆角全部取自令牌；此处不出现具体色值。 */

/* ── 基础层：字体、正文色、页面底色 ───────────────────────────── */
QWidget {
    font-family: {{font.family.sans}};
    font-size: {{font.size.base}}px;
    color: {{color.text}};
    background-color: {{color.page}};
}
QMainWindow {
    background-color: {{color.page}};
}
QWidget#Sidebar {
    background-color: {{color.surface}};
    border-right: 1px solid {{color.border}};
}
QFrame#Card {
    background-color: {{color.surface}};
    border: 1px solid {{color.border}};
    border-radius: {{radius.md}}px;
}
QFrame#Divider {
    background-color: {{color.border}};
    border: none;
    max-height: 1px;
}

/* ── 文本：四级层级；辅助文字用次要色 ────────────────────────── */
QLabel {
    color: {{color.text}};
    background: transparent;
}
QLabel[role="title"] {
    font-size: {{font.size.xl}}px;
    font-weight: {{font.weight.semibold}};
    color: {{color.text}};
}
QLabel[role="heading"] {
    font-size: {{font.size.lg}}px;
    font-weight: {{font.weight.medium}};
    color: {{color.text}};
}
QLabel[role="caption"] {
    font-size: {{font.size.xs}}px;
    color: {{color.text-secondary}};
}
QLabel[role="numeric"] {
    font-family: {{font.family.mono}};
    font-size: {{font.size.lg}}px;
    font-weight: {{font.weight.semibold}};
}

/* ── 空态 / 错态 / 加载态（动态属性，由 set_state() 切换） ─────── */
QLabel[state="empty"] {
    color: {{color.text-secondary}};
    font-size: {{font.size.base}}px;
    padding: {{space.6}}px;
}
QLabel[state="error"] {
    color: {{color.danger}};
    font-size: {{font.size.base}}px;
    padding: {{space.2}}px;
    background-color: {{color.danger-subtle}};
    border: 1px solid {{color.danger}};
    border-radius: {{radius.sm}}px;
}
QLabel[state="loading"] {
    color: {{color.text-secondary}};
    font-size: {{font.size.sm}}px;
}

/* ── 状态标签：语义四色，但状态同时有文字，不靠颜色单独承载含义 ── */
QLabel[status="danger"] {
    color: {{color.danger}};
    font-size: {{font.size.sm}}px;
    font-weight: {{font.weight.medium}};
}
QLabel[status="warning"] {
    color: {{color.warning}};
    font-size: {{font.size.sm}}px;
    font-weight: {{font.weight.medium}};
}
QLabel[status="success"] {
    color: {{color.success}};
    font-size: {{font.size.sm}}px;
    font-weight: {{font.weight.medium}};
}
QLabel[status="info"] {
    color: {{color.info}};
    font-size: {{font.size.sm}}px;
    font-weight: {{font.weight.medium}};
}

/* ── 按钮：默认 / 悬停 / 按下 / 焦点 / 禁用 + 三个变体 ─────────── */
QPushButton {
    background-color: {{color.surface}};
    color: {{color.text}};
    border: 1px solid {{color.border-strong}};
    border-radius: {{radius.md}}px;
    padding: 0 {{space.4}}px;
    min-height: {{size.control}}px;
    font-size: {{font.size.base}}px;
}
QPushButton:hover {
    background-color: {{color.row-hover}};
    border-color: {{color.brand-border}};
}
QPushButton:pressed {
    background-color: {{color.surface-muted}};
    border-color: {{color.brand-active}};
}
QPushButton:focus {
    border: 2px solid {{color.ring}};
}
QPushButton:disabled {
    background-color: {{color.surface-muted}};
    color: {{color.text-placeholder}};
    border-color: {{color.border}};
}
QPushButton[variant="primary"] {
    background-color: {{color.brand}};
    color: {{color.on-brand}};
    border-color: {{color.brand}};
    font-weight: {{font.weight.medium}};
}
QPushButton[variant="primary"]:hover {
    background-color: {{color.brand-hover}};
    border-color: {{color.brand-hover}};
}
QPushButton[variant="primary"]:pressed {
    background-color: {{color.brand-active}};
    border-color: {{color.brand-active}};
}
QPushButton[variant="primary"]:disabled {
    background-color: {{color.surface-muted}};
    color: {{color.text-placeholder}};
    border-color: {{color.border}};
}
QPushButton[variant="danger"] {
    background-color: {{color.danger}};
    color: {{color.on-brand}};
    border-color: {{color.danger}};
}
QPushButton[variant="danger"]:hover {
    background-color: {{color.danger-hover}};
    border-color: {{color.danger-hover}};
}
QPushButton[variant="danger"]:disabled {
    background-color: {{color.surface-muted}};
    color: {{color.text-placeholder}};
    border-color: {{color.border}};
}
QToolButton {
    background-color: transparent;
    color: {{color.text-secondary}};
    border: none;
    border-radius: {{radius.sm}}px;
    padding: {{space.1}}px {{space.2}}px;
    min-height: {{size.control-sm}}px;
}
QToolButton:hover {
    background-color: {{color.row-hover}};
    color: {{color.text}};
}
QToolButton:pressed {
    background-color: {{color.surface-muted}};
}
QToolButton:focus {
    border: 1px solid {{color.ring}};
}
QToolButton:disabled {
    color: {{color.text-placeholder}};
}

/* ── 输入类控件：焦点可见 / 禁用 / 错误态 ─────────────────────── */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QDateTimeEdit {
    background-color: {{color.surface}};
    color: {{color.text}};
    border: 1px solid {{color.border-strong}};
    border-radius: {{radius.md}}px;
    padding: 0 {{space.3}}px;
    min-height: {{size.control}}px;
    font-size: {{font.size.base}}px;
    selection-background-color: {{color.brand}};
    selection-color: {{color.on-brand}};
}
QLineEdit:hover, QTextEdit:hover, QSpinBox:hover {
    border-color: {{color.brand-border}};
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus, QDateTimeEdit:focus {
    border: 2px solid {{color.ring}};
}
QLineEdit:disabled, QTextEdit:disabled, QSpinBox:disabled {
    background-color: {{color.surface-muted}};
    color: {{color.text-placeholder}};
    border-color: {{color.border}};
}
QLineEdit[state="error"], QTextEdit[state="error"] {
    border: 1px solid {{color.danger}};
}

/* ── 下拉与勾选 ─────────────────────────────────────────────── */
QComboBox {
    background-color: {{color.surface}};
    color: {{color.text}};
    border: 1px solid {{color.border-strong}};
    border-radius: {{radius.md}}px;
    padding: 0 {{space.3}}px;
    min-height: {{size.control}}px;
    font-size: {{font.size.base}}px;
}
QComboBox:hover {
    border-color: {{color.brand-border}};
}
QComboBox:focus {
    border: 2px solid {{color.ring}};
}
QComboBox:disabled {
    background-color: {{color.surface-muted}};
    color: {{color.text-placeholder}};
}
QComboBox::drop-down {
    border: none;
    width: {{space.6}}px;
}
QComboBox QAbstractItemView {
    background-color: {{color.surface}};
    color: {{color.text}};
    border: 1px solid {{color.border}};
    selection-background-color: {{color.row-selected}};
    selection-color: {{color.text}};
}
QCheckBox, QRadioButton {
    color: {{color.text}};
    spacing: {{space.2}}px;
    font-size: {{font.size.base}}px;
}
QCheckBox:focus, QRadioButton:focus {
    color: {{color.brand}};
}
QCheckBox:disabled, QRadioButton:disabled {
    color: {{color.text-placeholder}};
}

/* ── 表格：核查类产品的主界面，粘性表头 + 行悬停 + 选中态 ──────── */
QTableView {
    background-color: {{color.surface}};
    alternate-background-color: {{color.page}};
    color: {{color.text}};
    border: 1px solid {{color.border}};
    border-radius: {{radius.md}}px;
    gridline-color: {{color.border}};
    selection-background-color: {{color.row-selected}};
    selection-color: {{color.text}};
    font-size: {{font.size.sm}}px;
}
QTableView:focus {
    border: 2px solid {{color.ring}};
}
QTableView::item {
    padding: {{space.1}}px {{space.3}}px;
    border: none;
}
QTableView::item:hover {
    background-color: {{color.row-hover}};
}
QTableView::item:selected {
    background-color: {{color.row-selected}};
    color: {{color.text}};
}
QHeaderView::section {
    background-color: {{color.surface-muted}};
    color: {{color.text-secondary}};
    border: none;
    border-bottom: 1px solid {{color.border}};
    padding: {{space.2}}px {{space.3}}px;
    font-size: {{font.size.xs}}px;
    font-weight: {{font.weight.medium}};
}
QHeaderView::section:hover {
    background-color: {{color.row-hover}};
    color: {{color.text}};
}
QTableCornerButton::section {
    background-color: {{color.surface-muted}};
    border: none;
    border-bottom: 1px solid {{color.border}};
}

/* ── 滚动条 ────────────────────────────────────────────────── */
QScrollBar:vertical {
    background: transparent;
    width: {{space.3}}px;
    margin: 0;
}
QScrollBar:horizontal {
    background: transparent;
    height: {{space.3}}px;
    margin: 0;
}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background-color: {{color.border-strong}};
    border-radius: {{radius.sm}}px;
    min-height: {{size.row-compact}}px;
    min-width: {{size.row-compact}}px;
}
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {
    background-color: {{color.text-placeholder}};
}
QScrollBar::add-line, QScrollBar::sub-line {
    height: 0;
    width: 0;
}
QScrollBar::add-page, QScrollBar::sub-page {
    background: transparent;
}

/* ── 标签页 ────────────────────────────────────────────────── */
QStackedWidget {
    background-color: transparent;
    border: none;
}
QTabWidget::pane {
    border: 1px solid {{color.border}};
    border-radius: {{radius.md}}px;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: {{color.text-secondary}};
    border: none;
    border-bottom: 2px solid transparent;
    padding: {{space.2}}px {{space.4}}px;
    font-size: {{font.size.base}}px;
}
QTabBar::tab:hover {
    color: {{color.text}};
}
QTabBar::tab:selected {
    color: {{color.brand}};
    border-bottom: 2px solid {{color.brand}};
    font-weight: {{font.weight.medium}};
}
QTabBar::tab:focus {
    color: {{color.brand}};
}
QTabBar::tab:disabled {
    color: {{color.text-placeholder}};
}

/* ── 菜单、状态栏、提示、进度条 ──────────────────────────────── */
QMenuBar {
    background-color: {{color.surface}};
    color: {{color.text}};
    border-bottom: 1px solid {{color.border}};
}
QMenuBar::item {
    background: transparent;
    padding: {{space.2}}px {{space.3}}px;
}
QMenuBar::item:selected {
    background-color: {{color.row-hover}};
}
QMenuBar::item:focus {
    color: {{color.brand}};
}
QMenu {
    background-color: {{color.surface}};
    color: {{color.text}};
    border: 1px solid {{color.border}};
    border-radius: {{radius.md}}px;
    padding: {{space.1}}px;
}
QMenu::item {
    padding: {{space.2}}px {{space.4}}px;
    border-radius: {{radius.sm}}px;
}
QMenu::item:selected {
    background-color: {{color.row-selected}};
    color: {{color.text}};
}
QMenu::item:disabled {
    color: {{color.text-placeholder}};
}
QMenu::separator {
    height: 1px;
    background: {{color.border}};
    margin: {{space.1}}px {{space.2}}px;
}
QStatusBar {
    background-color: {{color.surface}};
    color: {{color.text-secondary}};
    border-top: 1px solid {{color.border}};
    font-size: {{font.size.xs}}px;
}
QStatusBar::item {
    border: none;
}
QToolTip {
    background-color: {{color.text}};
    color: {{color.surface}};
    border: 1px solid {{color.border-strong}};
    border-radius: {{radius.sm}}px;
    padding: {{space.2}}px {{space.3}}px;
    font-size: {{font.size.xs}}px;
}
QProgressBar {
    background-color: {{color.surface-muted}};
    border: 1px solid {{color.border}};
    border-radius: {{radius.sm}}px;
    height: 8px;
    text-align: center;
    font-size: {{font.size.xs}}px;
    color: {{color.text-secondary}};
}
QProgressBar::chunk {
    background-color: {{color.brand}};
    border-radius: {{radius.sm}}px;
}
QProgressBar[state="loading"] {
    border-color: {{color.brand-border}};
}
QGroupBox {
    border: 1px solid {{color.border}};
    border-radius: {{radius.md}}px;
    margin-top: {{space.4}}px;
    padding-top: {{space.2}}px;
    font-size: {{font.size.base}}px;
    font-weight: {{font.weight.medium}};
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: {{space.3}}px;
    padding: 0 {{space.2}}px;
    color: {{color.text-secondary}};
}
QSplitter::handle {
    background-color: {{color.border}};
}
QSplitter::handle:hover {
    background-color: {{color.brand-border}};
}
QListWidget, QTreeWidget {
    background-color: {{color.surface}};
    color: {{color.text}};
    border: 1px solid {{color.border}};
    border-radius: {{radius.md}}px;
    font-size: {{font.size.sm}}px;
}
QListWidget::item:selected, QTreeWidget::item:selected {
    background-color: {{color.row-selected}};
    color: {{color.text}};
}
QListWidget::item:hover, QTreeWidget::item:hover {
    background-color: {{color.row-hover}};
}
"""


def build_qss(tokens: dict[str, Any] | None = None, variant: str = "light") -> str:
    """渲染该变体的 QSS 文本。模板里只出现 ``{{令牌路径}}`` 占位符。"""
    data = tokens if tokens is not None else load_tokens()
    flat = resolve_tokens(data, variant)
    out = QSS_TEMPLATE.replace("{{variant}}", variant)
    for key, value in flat.items():
        out = out.replace("{{" + key + "}}", str(value))
    leftover = [seg for seg in out.split("{{")[1:] if "}}" in seg]
    if leftover:
        raise KeyError(f"模板占位符未解析：{sorted({s.split('}}')[0] for s in leftover})}")
    return out


def write_qss(variant: str = "light", path: Path | None = None, tokens: dict[str, Any] | None = None) -> Path:
    """生成并落盘 QSS，返回落盘路径。"""
    target = Path(path) if path else (QSS_PATH if variant == "light" else QSS_DARK_PATH)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_qss(tokens, variant), encoding="utf-8")
    return target


def qss_path_for(variant: str = "light") -> Path:
    """该变体的 QSS 落盘路径。"""
    if variant not in VARIANTS:
        raise ValueError(f"未知配色变体：{variant}（可选：{VARIANTS}）")
    return QSS_PATH if variant == "light" else QSS_DARK_PATH


def load_qss(variant: str = "light") -> str:
    """读该变体的 QSS；落盘产物缺失时回落到现生成（保证界面不会因缺文件起不来）。"""
    path = qss_path_for(variant)
    if path.exists():
        return path.read_text(encoding="utf-8")
    return build_qss(variant=variant)


def write_tokens_css(tokens: dict[str, Any] | None = None, path: Path | None = None) -> Path:
    """导出 CSS 变量（``tokens.css``），供文档与后续 Web 面板复用同一套令牌。"""
    data = tokens if tokens is not None else load_tokens()
    target = Path(path) if path else TOKENS_CSS
    lines = [
        "/* tokens.css —— 由 src/hospital_handover/ui/theme.py 从 tokens.json 导出。",
        "   浅色为默认；深色为独立令牌组，不是浅色反相。 */",
        "",
    ]
    for variant in VARIANTS:
        flat = resolve_tokens(data, variant)
        selector = ":root" if variant == "light" else '[data-theme="dark"]'
        lines.append(f"{selector} {{")
        for key in sorted(flat):
            if not key.startswith(("color.", "font.", "space.", "radius.", "duration.", "size.")):
                continue
            value = flat[key]
            if isinstance(value, (int, float)):
                value = f"{value}px" if key.startswith(("space.", "radius.", "size.")) else str(value)
            lines.append(f"  --{key.replace('.', '-')}: {value};")
        lines.append("}")
        lines.append("")
    lines += [
        "/* 动效降级：时长归零，只保留透明度变化，信息不丢失。",
        "   Qt 侧对应 theme.reduced_motion_enabled()（环境变量 HH_REDUCED_MOTION）。 */",
        "@media (prefers-reduced-motion: reduce) {",
        "  :root {",
        "    --duration-1: 0ms;",
        "    --duration-2: 0ms;",
        "    --duration-3: 0ms;",
        "    --duration-4: 0ms;",
        "  }",
        "}",
        "",
    ]
    target.write_text("\n".join(lines), encoding="utf-8")
    return target


# --------------------------------------------------------------------------- 运行时辅助

def reduced_motion_enabled() -> bool:
    """动效降级开关（Web 端 ``prefers-reduced-motion`` 的 Qt 对应）。

    读取环境变量 ``HH_REDUCED_MOTION``，取 ``1/true/on`` 即视为开启：动效关闭，
    但信息不丢失（进度条改为静态色块，提示改为直接显示文案）。
    """
    return os.environ.get("HH_REDUCED_MOTION", "").strip().lower() in {"1", "true", "on", "yes"}


def motion_duration_ms(name: str) -> int:
    """按 :data:`MOTION_PLAN` 取动效时长（毫秒）。

    只有三个允许的动效点；降级开启时返回 0。
    """
    if name not in MOTION_PLAN:
        raise KeyError(f"未定义的动效点：{name}（允许：{sorted(MOTION_PLAN)}）")
    if reduced_motion_enabled():
        return 0
    tokens = load_tokens()
    return int(resolve_tokens(tokens, "light")[f"duration.{MOTION_PLAN[name]}"])


def apply_theme(app: Any, variant: str = "light") -> str:
    """把该变体的 QSS 装到 ``QApplication`` 上，返回装入的 QSS 文本。

    深浅两套令牌都备好；跟随系统时由调用方按 ``QApplication`` 的调色板决定变体。
    """
    qss = load_qss(variant)
    app.setStyleSheet(qss)
    return qss


def set_state(widget: Any, state: str) -> None:
    """切控件状态（``loading`` / ``empty`` / ``error`` …），QSS 动态属性生效。

    Qt 的动态属性选择器要求属性变更后重新抛光控件，否则不重绘。
    """
    if state not in UI_STATES:
        raise ValueError(f"未知界面状态：{state}（允许：{UI_STATES}）")
    widget.setProperty("state", state)
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


def tabular_font(size: int = 13, weight: int = 400) -> Any:
    """表格数字列用的等宽数字字体。

    QSS 不支持 ``font-variant-numeric: tabular-nums``，这里用等宽字体达到同样的
    「数字不跳字」效果——时间列、计数列必须走这个字体。
    """
    from PySide6.QtGui import QFont

    font = QFont()
    font.setStyleHint(QFont.StyleHint.TypeWriter)
    font.setFixedPitch(True)
    font.setPointSize(max(6, round(size * 0.75)))
    font.setWeight(QFont.Weight(weight))
    return font


def main(argv: list[str] | None = None) -> int:
    """``python -m hospital_handover.ui.theme --write``：重新生成 QSS 与 tokens.css。"""
    import argparse

    parser = argparse.ArgumentParser(description="从 tokens.json 生成 theme.qss")
    parser.add_argument("--write", action="store_true", help="落盘 theme.qss / theme.dark.qss / tokens.css")
    parser.add_argument("--variant", default="light", choices=list(VARIANTS))
    args = parser.parse_args(argv)

    tokens = load_tokens()
    if args.write:
        for variant in VARIANTS:
            print(f"已生成 {write_qss(variant, tokens=tokens)}")
        print(f"已生成 {write_tokens_css(tokens)}")
    else:
        print(build_qss(tokens, args.variant))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
