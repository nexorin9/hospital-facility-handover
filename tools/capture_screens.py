"""离屏渲染主屏骨架的四个状态 → PNG。

产物落在 ``docs/screenshots/_skeleton/``：

* ``main.png``   —— 主屏满数据（默认态）
* ``empty.png``  —— 空态（还没读入当班素材）
* ``error.png``  —— 错态（取数失败，凭据位缺失）
* ``loading.png``—— 加载态（正在拉取当班素材）

这是**真实 Qt 控件 + 真实 ``theme.qss`` 的离屏渲染**，不是设计稿；骨架阶段不接业务
逻辑，表格里的行来自本地样例数据（``ui/sample_data.py``）。

用法::

    python tools/capture_screens.py
    python tools/capture_screens.py --width 1280 --height 800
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

from PySide6.QtWidgets import QApplication  # noqa: E402

from hospital_handover.ui.app import HandoverWindow  # noqa: E402
from hospital_handover.ui.theme import apply_theme  # noqa: E402

OUT_DIR = PROJECT_ROOT / "docs" / "screenshots" / "_skeleton"

#: 状态 → 文件名
SHOTS = (
    ("default", "main"),
    ("empty", "empty"),
    ("error", "error"),
    ("loading", "loading"),
)


def capture_all(width: int, height: int, out_dir: Path = OUT_DIR) -> list[Path]:
    """把四个状态各渲染一张，返回落盘路径。"""
    app = QApplication.instance() or QApplication(sys.argv[:1])
    apply_theme(app, "light")
    out_dir.mkdir(parents=True, exist_ok=True)

    paths: list[Path] = []
    window = HandoverWindow()
    window.resize(width, height)
    window.show()
    app.processEvents()

    for state, filename in SHOTS:
        window.set_view_state(state)
        app.processEvents()
        path = out_dir / f"{filename}.png"
        window.grab().save(str(path))
        paths.append(path)

    window.close()
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="离屏渲染主屏骨架四态")
    parser.add_argument("--width", type=int, default=1440)
    parser.add_argument("--height", type=int, default=900)
    parser.add_argument("--out", default=str(OUT_DIR))
    args = parser.parse_args(argv)

    paths = capture_all(args.width, args.height, Path(args.out))
    for path in paths:
        print(f"已生成 {path}（{path.stat().st_size} 字节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
