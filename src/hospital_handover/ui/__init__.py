"""界面层：桌面常驻小工具的骨架与主题。

* **主题层**（任务 2）：设计令牌真源 ``design-system/default/tokens.json``
  → :mod:`hospital_handover.ui.theme` 生成 ``theme.qss`` / ``theme.dark.qss``；
* **骨架层**（任务 3）：主屏 :mod:`hospital_handover.ui.app`、表格模型
  :mod:`hospital_handover.ui.table_model`、自绘时间轴 :mod:`hospital_handover.ui.timeline`、
  托盘 :mod:`hospital_handover.ui.tray`、本地 SVG 图标 :mod:`hospital_handover.ui.icons`。

骨架层一律走令牌，不写裸色值；主题层刻意不在包级导入 Qt（保持「只要令牌不要 GUI」
也能用的能力），所以这里只导出主题相关的名字，其余模块按需直接 import。
"""

from .theme import (
    MOTION_PLAN,
    UI_STATES,
    VARIANTS,
    apply_theme,
    build_qss,
    load_tokens,
    motion_duration_ms,
    resolve_tokens,
    set_state,
    tabular_font,
    write_qss,
)

__all__ = [
    "MOTION_PLAN",
    "UI_STATES",
    "VARIANTS",
    "apply_theme",
    "build_qss",
    "load_tokens",
    "motion_duration_ms",
    "resolve_tokens",
    "set_state",
    "tabular_font",
    "write_qss",
]
